#include <eoncardio0d/cardio.hpp>

#include "mynard.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace eon::cardio {

// RK4 with stage-local algebraic pressure constraints. Inertial branches and Mynard valves carry
// flow state. All other flows and all pressures are refreshed at every stage.
State Network::rk_step(double time, double h, const State& old) const {
    std::vector<std::size_t> constrained;
    for (std::size_t i=0; i<cfg_.nodes.size(); ++i) {
        const auto& u = cfg_.nodes[i];
        if (u.s || u.slope || u.activation == Activation::junction) constrained.push_back(i);
    }
    const auto evaluate = [&](double t, State& y) {
        auto E = elastance(t);
        const double cuff_p = cfg_.cuff_protocol ?
            cfg_.cuff_protocol->pressure(t, cuff_displacement(cfg_, y.v)) : 0.;
        State dy;
        dy.v.resize(y.v.size());
        dy.q.resize(y.q.size());
        dy.motion.resize(n_motion_);
        for (std::size_t i = 0; i < y.v.size(); ++i) {
            const auto& u = cfg_.nodes[i];
            const double v=y.v[i]-u.v0;
            if (u.cuff_wall) {
                const auto& wall = *u.cuff_wall;
                const double r = y.v[i]/u.v0;
                if (!(r > 0 && r < wall.limit()))
                    throw std::domain_error("Cuff wall outside volume domain at " + u.name + ". Reduce dt.");
                y.p[i] = u.pext + wall.transmission*cuff_p + wall.pressure(r);
                E[i] = wall.derivative(r)/u.v0;
                continue;
            }
            y.p[i] = u.pext + E[i]*v;
            if (u.activation == Activation::cosine_exp || u.activation == Activation::mixed_cosine) {
                // Mixed pressure law, not a linear time-varying elastance.
                const double a = std::clamp((E[i]-u.ep)/u.ea,0.0,1.0);
                const double z = u.passive_exponent*v;
                y.p[i] = u.pext + a*u.ea*v + (1-a)*u.passive_amplitude*std::expm1(z);
                E[i] = a*u.ea + (1-a)*u.ep*std::exp(z);
            }
            if (u.beta>0) {
                // Invert the integrated exponential compliance at every stage.
                const double z = u.beta*u.ep*v;
                if (!(z<1.)) throw std::runtime_error("Exponential C overfilled: "+u.name);
                y.p[i] = u.pext - std::log1p(-z)/u.beta;
                E[i] = u.ep/(1.-z);  // tangent for the local stability check
            }
            if (u.pactive>0)
                y.p[i] += u.pactive*((E[i]-u.ep)/u.ea);
        }
        // Project before any pressure law reads an inertial flow.
        for (std::size_t j=0; j<links_.size(); ++j)
            if (cfg_.branches[j].valve && cfg_.branches[j].l>0)
                y.q[j]=std::max(y.q[j],0.);
        auto rates = [&] {
            // Junction/viscous pressures may feed a Mynard chamber through R.
            cardiac_pressure(y,E);
            std::fill(dy.v.begin(),dy.v.end(),0.);
            std::fill(dy.motion.begin(),dy.motion.end(),0.);
            if (!layers_.empty()) coronary_flow(y);
            std::size_t k = 0, z = zeta_offset_;
            for (std::size_t j = 0; j < links_.size(); ++j) {
                const auto& e = cfg_.branches[j];
                const auto [a,b] = links_[j];
                const double dp = y.p[a]-y.p[b];
                double& q = y.q[j];
                if (!layers_.empty() && coronary_leg_[j]) {
                    // T17-T19 already evaluated with this stage’s tissue pressure.
                } else if (e.cuff_resistor) {
                    const auto i = cfg_.nodes[a].cuff_wall ? a : b;
                    const double ratio = y.v[i]/cfg_.nodes[i].vinit;
                    const double conductance = ratio*ratio/e.r;
                    if (h*(E[a]+E[b])*conductance > 2.785293563)
                        throw std::runtime_error("Unresolved cuff resistance at " + e.name + ". Reduce dt.");
                    q = dp * conductance;
                } else if (e.dynamic_valve) {
                    // T12-T15, in CGS. Evolve q, not q/A. The Bernoulli loss
                    // permits signed closing flow and has a closed-contact limit.
                    const auto& w = *e.dynamic_valve;
                    const double pressure = dp*detail::cgs_per_mmhg;
                    const double rate = (pressure >= 0 ? w.kvo : w.kvc)*pressure;
                    if (std::abs(rate)*h > 1.5)
                        throw std::runtime_error("Unresolved valve motion at " + e.name +
                            ". Increase steps_per_cycle.");
                    const double opening = std::clamp(y.motion[z],0.0,1.0);
                    dy.motion[z++] = rate*(pressure >= 0 ? 1-opening : opening);
                    const double area = w.amin + (w.amax-w.amin)*opening;
                    if (area == 0) {
                        q = 0;
                        dy.q[j] = 0;
                    } else {
                        dy.q[j] = (area*pressure/w.rho - 0.5*q*std::abs(q/area))/w.length;
                    }
                } else if (e.bed) {
                    q = detail::flux(e,y.p[a],y.p[b],0,false).q;
                } else if (e.kp > 0) {
                    const double theta = y.motion[k], w = y.motion[k+1];
                    // The historical scheme projects only at accepted steps.
                    // Bounded geometry prevents trial stages from admitting flow
                    // through negative angles or beyond the mechanical opening.
                    const double geometry = cfg_.bounded_leaflet ?
                        std::clamp(theta, e.min_angle, e.stop) : theta;
                    const double c = std::cos(geometry);
                    const double ratio = (1-c)/(1-std::cos(e.reference));
                    q = e.cq*ratio*ratio*std::copysign(std::sqrt(std::abs(dp)), dp);
                    const double accel = (e.kp*dp + e.kb*q)*c - e.kf*w
                                         - e.kv*std::max(0.0,q)*std::sin(2*geometry);
                    // Hold the leaflet at contact until the torque reverses.
                    if (!((theta <= e.min_angle && w <= 0 && accel <= 0) ||
                          (theta >= e.stop && w >= 0 && accel >= 0))) {
                        dy.motion[k] = w;
                        dy.motion[k+1] = accel;
                    }
                    k += 2;
                } else if (e.cq > 0) {
                    q = e.cq*std::sqrt(std::max(0.0,dp));
                } else if (e.l > 0) {
                    // A unilateral inertial valve sticks at zero until forward forcing resumes.
                    dy.q[j] = (dp - (e.r + e.k*std::abs(q))*q)/e.l;
                    if (e.valve && q == 0) dy.q[j] = std::max(dy.q[j],0.);
                } else {
                    // Negative real axis limit of classical RK4 for a local
                    // two-node linear pressure-relaxation mode. A switching
                    // diode can otherwise repeat an erroneous waveform exactly.
                    // Passing this screen does not bound the full network spectrum.
                    if (e.k == 0 && (!e.valve || dp > 0) && h*(E[a]+E[b]) > 2.785293563*e.r)
                        throw std::runtime_error("RK4 linear branch stability limit exceeded at " +
                            e.name + ". Increase steps_per_cycle or use backward_euler.");
                    const double z = e.valve ? std::max(0.0,dp) : dp;
                    q = e.k == 0 ? z/e.r : z/(0.5*e.r + std::hypot(0.5*e.r,
                                                       std::sqrt(e.k)*std::sqrt(std::abs(z))));
                }
                dy.v[a] -= q;
                dy.v[b] += q;
            }
            // Store physical volumes. Opposite sweep rates integrate +/- A*l
            // without adding net blood. Pressure force uses Pa and area in m^2.
            constexpr double pa_per_mmhg = 133.322;
            for (std::size_t j = 0; j < kg_links_.size(); ++j) {
                const auto& d = cfg_.diaphragms[j];
                const auto [a,b] = kg_links_[j];
                const double x = y.motion[k], speed = y.motion[k+1];
                dy.motion[k] = speed;
                dy.motion[k+1] = (d.ksta*E[a] - d.kstv*E[b] +
                    (y.p[b]-y.p[a])*pa_per_mmhg*d.area - d.kf*speed - d.ke*x)/d.mass;
                const double sweep = 1e6*d.area*speed;
                dy.v[a] -= sweep;
                dy.v[b] += sweep;
                k += 2;
            }
            for (std::size_t i = 0; i < y.v.size(); ++i)
                if (cfg_.nodes[i].activation == Activation::pressure) dy.v[i] = 0;
        };
        const auto n = constrained.size();
        if (!n) rates();
        else {
            // The same branch laws produce both the pressure residual and the
            // integrated derivatives. Only the constrained pressures are unknown.
            const auto base = y.p;
            std::vector<double> jac(n*n), rhs(n), scale(n), plus(n), minus(n), origin(n);
            auto residual = [&](std::vector<double>& r) {
                rates();
                double norm = 0;
                for (std::size_t k=0; k<n; ++k) {
                    const auto i = constrained[k];
                    const auto& u = cfg_.nodes[i];
                    r[k] = u.activation == Activation::junction ? -u.qsource-dy.v[i] :
                        y.p[i]-base[i]-(u.s+u.slope*y.p[i])*dy.v[i];
                    if (!std::isfinite(r[k])) throw std::runtime_error("Invalid RK4 residual at "+u.name);
                    norm = std::max(norm,std::abs(r[k]));
                }
                return norm;
            };
            double norm = residual(rhs);
            for (int iter=0; norm>1e-10; ++iter) {
                if (iter == 32) throw std::runtime_error("RK4 pressure constraints did not converge");
                for (std::size_t k=0; k<n; ++k) {
                    double& p = y.p[constrained[k]];
                    origin[k] = p;
                    const double d = std::max(1.,std::abs(p))*std::max(1e-9,std::min(1e-5,norm*1e-3));
                    p = origin[k]+d;
                    residual(plus);
                    p = origin[k]-d;
                    residual(minus);
                    p = origin[k];
                    for (std::size_t l=0; l<n; ++l) jac[l*n+k] = (plus[l]-minus[l])/(2*d);
                }
                detail::linear_solve(jac,rhs,scale);
                for (double alpha=1;;alpha*=.5) {
                    if (alpha<1e-9) throw std::runtime_error("RK4 pressure line search failed");
                    for (std::size_t k=0; k<n; ++k) y.p[constrained[k]] = origin[k]-alpha*rhs[k];
                    const auto trial = residual(plus);
                    if (trial<norm) { norm=trial; rhs.swap(plus); break; }
                }
            }
            for (auto i : constrained) {
                const auto& u = cfg_.nodes[i];
                if (u.activation == Activation::junction) dy.v[i]=0;
                else if (u.s+u.slope*y.p[i]<-1e-12 || 1-u.slope*dy.v[i]<=0)
                    throw std::runtime_error("Nonphysical RK4 viscosity branch at "+u.name);
            }
        }
        dy.qmean = y.q;
        return dy;
    };

    State y = old;
    y.qmean.resize(links_.size());
    y.qforward.resize(links_.size());
    if (h == 0) {
        evaluate(time, y);
        y.qmean = y.q;
        for (std::size_t j = 0; j < links_.size(); ++j)
            y.qforward[j] = std::max(0.0, y.q[j]);
    } else {
        auto stage = [&](const State& slope, double dt) {
            for (auto member : {&State::v, &State::q, &State::motion}) {
                auto& z = y.*member;
                for (std::size_t i = 0; i < z.size(); ++i)
                    z[i] = (old.*member)[i] + dt*(slope.*member)[i];
            }
            return evaluate(time-h+dt, y);
        };
        const State k1 = evaluate(time-h, y);
        const State k2 = stage(k1, h/2);
        const State k3 = stage(k2, h/2);
        const State k4 = stage(k3, h);
        for (auto member : {&State::v, &State::q, &State::motion, &State::qmean}) {
            auto& z = y.*member;
            for (std::size_t i = 0; i < z.size(); ++i) {
                const double mean = ((k1.*member)[i] + 2*(k2.*member)[i] +
                                     2*(k3.*member)[i] + (k4.*member)[i])/6;
                z[i] = member == &State::qmean ? mean : (old.*member)[i] + h*mean;
            }
        }
        // Split before averaging. At closure a single step may contain both signs.
        for (std::size_t j = 0; j < links_.size(); ++j)
            y.qforward[j] = (std::max(0.0,k1.qmean[j]) + 2*std::max(0.0,k2.qmean[j]) +
                             2*std::max(0.0,k3.qmean[j]) + std::max(0.0,k4.qmean[j]))/6;
        // Inelastic projection at accepted step boundaries.
        std::size_t k = 0;
        for (const auto& e : cfg_.branches) if (e.kp > 0) {
            double& angle = y.motion[k];
            double& speed = y.motion[k+1];
            if (angle <= e.min_angle) { angle = e.min_angle; speed = std::max(0.0,speed); }
            if (angle >= e.stop) { angle = e.stop; speed = std::min(0.0,speed); }
            k += 2;
        }
        std::size_t z = zeta_offset_;
        for (std::size_t j=0; j<links_.size(); ++j) {
            const auto& w = cfg_.branches[j].dynamic_valve;
            if (!w) continue;
            double& opening = y.motion[z++];
            if (!std::isfinite(opening) || opening < -1e-10 || opening > 1+1e-10 ||
                !std::isfinite(y.q[j]))
                throw std::runtime_error("Invalid Mynard valve state. Decrease dt.");
            opening = std::clamp(opening,0.0,1.0);
            if (w->amin == 0 && opening < 1e-12) {
                opening = 0;
                y.q[j] = 0;
            }
        }
        evaluate(time, y);
    }
    for (auto member : {&State::v, &State::q, &State::p, &State::motion, &State::qmean, &State::qforward})
        for (double x : y.*member)
            if (!std::isfinite(x) || (member == &State::v && x < -1e-9))
                throw std::runtime_error("Invalid RK4 state at t=" + std::to_string(time) +
                                         ". Check parameters and decrease dt.");
    return y;
}

} // namespace eon::cardio
