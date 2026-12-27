#include <eoncardio0d/core.hpp>

#include "mynard.hpp"
#include "branch_laws.hpp"
#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace eon::cardio {

// Recompute rates on every pressure trial. dy.q is differential only for
// inertial links and dynamic valves. The other flows are algebraic outputs.
void Network::rk_rates(State& y, State& dy, double h, detail::Stepper& work) const {
    const auto& E = work.elastance;
    // Junction/viscous pressures may feed a Mynard chamber through R.
    cardiac_pressure(y, work);
    std::fill(dy.v.begin(),dy.v.end(),0.);
    std::fill(dy.motion.begin(),dy.motion.end(),0.);
    if (!layers_.empty()) coronary_flow(y, E);
    std::size_t k = 0, z = zeta_offset_;
    for (std::size_t j = 0; j < links_.size(); ++j) {
        const auto& e = cfg_.branches[j];
        const auto [a,b] = links_[j];
        const double dp = y.p[a]-y.p[b];
        double& q = y.q[j];
        if (!layers_.empty() && coronary_leg_[j]) {
            // T17-T19 already evaluated with this stage’s tissue pressure.
        } else if (!flow_terminal_.empty() && (flow_terminal_[a] || flow_terminal_[b])) {
            // The pressure adjusts to the imposed flow. This resistor does
            // not create a storage relaxation mode, even for very small R.
            const bool upstream = flow_terminal_[a];
            const auto i = upstream ? a : b;
            const double imposed = work.supply.empty() ? cfg_.nodes[i].qsource : work.supply[i];
            q = upstream ? imposed : -imposed;
            y.p[i] = y.p[upstream ? b : a] + imposed*(e.r + e.k*std::abs(imposed));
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
        } else if (e.l > 0) {
            // A unilateral inertial valve sticks at zero until forward forcing resumes.
            dy.q[j] = (dp - (e.r + e.k*std::abs(q))*q)/e.l;
            if (e.valve && q == 0) dy.q[j] = std::max(dy.q[j],0.);
        } else {
            const double theta = e.kp > 0 ? y.motion[k] : 0.;
            const auto flux = detail::algebraic_flux(cfg_, y, j, a, b, theta);
            q = flux.q;
            // RK4's negative-real-axis limit screens local linear relaxation.
            // Passing it does not bound the full network spectrum.
            constexpr double limit = 2.785293563;
            if (e.cuff_resistor) {
                if (h*(E[a]+E[b])*flux.da > limit)
                    throw std::runtime_error("Unresolved cuff resistance at " + e.name + ". Reduce dt.");
            } else if (e.r > 0 && e.k == 0 && (!e.valve || dp > 0) &&
                       h*(E[a]+E[b]) > limit*e.r) {
                throw std::runtime_error("RK4 linear branch stability limit exceeded at " +
                    e.name + ". Increase steps_per_cycle or use backward_euler.");
            }
            if (e.kp > 0) {
                const double w = y.motion[k+1];
                // The historical scheme projects only at accepted steps.
                // Bounded geometry prevents trial stages from admitting flow
                // through negative angles or beyond the mechanical opening.
                const double geometry = detail::leaflet_angle(e, theta, cfg_.bounded_leaflet);
                const double c = std::cos(geometry);
                const double accel = (e.kp*dp + e.kb*q)*c - e.kf*w
                                     - e.kv*std::max(0.0,q)*std::sin(2*geometry);
                // Hold the leaflet at contact until the torque reverses.
                if (!((theta <= e.min_angle && w <= 0 && accel <= 0) ||
                      (theta >= e.stop && w >= 0 && accel >= 0))) {
                    dy.motion[k] = w;
                    dy.motion[k+1] = accel;
                }
                k += 2;
            }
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
        if (cfg_.nodes[i].activation == Activation::pressure ||
            (!flow_terminal_.empty() && flow_terminal_[i])) dy.v[i] = 0;
        else if (!work.supply.empty() && cfg_.nodes[i].activation == Activation::passive)
            dy.v[i] += work.supply[i];
}

// Algebraic constraints are solved at the trial time, including at initialization.
void Network::rk_stage(double t, double cycle_time, double lag, double h, State& y, State& dy,
                       detail::Stepper& work) const {
    auto& E = work.elastance;
    elastance(cycle_time, E);
    work.sample_boundaries(*this, cycle_time, lag, y);
    const double cuff_p = cfg_.cuff_protocol ?
        cfg_.cuff_protocol->pressure(t, cuff_displacement(cfg_, y.v)) : 0.;
    dy.v.resize(y.v.size());
    dy.q.assign(y.q.size(), 0.);
    dy.motion.resize(n_motion_);
    for (std::size_t i = 0; i < y.v.size(); ++i) {
        const auto& u = cfg_.nodes[i];
        const double v=y.v[i]-u.v0;
        if (u.activation == Activation::pressure_law) {
            const auto wall = u.pressure_law(t, y.v[i]);
            if (!std::isfinite(wall.pressure_mmhg) ||
                !std::isfinite(wall.tangent_mmhg_per_ml) ||
                (wall.tangent_mmhg_per_ml < 0 && !u.allow_negative_tangent))
                throw std::domain_error("Invalid RK4 pressure law response at " + u.name);
            y.p[i] = wall.pressure_mmhg;
            // For the explicit branch time-scale screen only. Never clip
            // the pressure, or cancel one port's scale against another.
            E[i] = std::abs(wall.tangent_mmhg_per_ml);
            continue;
        }
        if (u.cuff_wall) {
            const auto& wall = *u.cuff_wall;
            const double r = y.v[i]/u.v0;
            if (!(r > 0 && r < wall.limit()))
                throw std::domain_error("Cuff wall outside volume domain at " + u.name + ". Reduce dt.");
            y.p[i] = u.pext + wall.transmission*cuff_p + wall.pressure(r);
            E[i] = wall.derivative(r)/u.v0;
            continue;
        }
        const double pext = work.exterior.empty() ? u.pext : work.exterior[i];
        y.p[i] = pext + E[i]*v;
        if (u.activation == Activation::cosine_exp || u.activation == Activation::mixed_cosine) {
            // Mixed pressure law, not a linear time-varying elastance.
            const double a = std::clamp((E[i]-u.ep)/u.ea,0.0,1.0);
            const double z = u.passive_exponent*v;
            y.p[i] = u.pext + a*u.ea*v + (1-a)*u.passive_amplitude*std::expm1(z);
            if (u.passive_offset != 0) y.p[i] += (1-a)*u.passive_offset;
            E[i] = a*u.ea + (1-a)*u.ep*std::exp(z);
        }
        if (u.beta>0) {
            // Invert the integrated exponential compliance at every stage.
            const double z = u.beta*u.ep*v;
            if (!(z<1.)) throw std::runtime_error("Exponential C overfilled: "+u.name);
            y.p[i] = pext - std::log1p(-z)/u.beta;
            E[i] = u.ep/(1.-z);  // tangent for the local stability check
        }
        if (u.pactive>0)
            y.p[i] += u.pactive*((E[i]-u.ep)/u.ea);
    }
    // Project before any pressure law reads an inertial flow.
    // A stage-only contact retains its signed RK coordinate in motion.
    // No negative coordinate may enter a flux, including at the endpoint.
    auto raw = n_motion_ - stage_only_.size();
    for (auto j : stage_only_) y.q[j] = y.motion[raw++];
    std::size_t z = zeta_offset_;
    for (std::size_t j=0; j<links_.size(); ++j) {
        const auto& e = cfg_.branches[j];
        if (e.valve && e.l>0) y.q[j]=std::max(y.q[j],0.);
        if (e.dynamic_valve && y.motion[z++] <= 0 && e.dynamic_valve->amin == 0)
            y.q[j]=0.;
    }

    if (constrained_.empty()) rk_rates(y, dy, h, work);
    else rk_constraints(y, dy, h, work);
    raw = n_motion_ - stage_only_.size();
    for (auto j : stage_only_) dy.motion[raw++] = dy.q[j];
    dy.qmean = y.q;
}

void Network::rk_constraints(State& y, State& dy, double h, detail::Stepper& work) const {
    const auto& constrained = constrained_;
    const auto n = constrained.size();
    // The same branch laws produce both the pressure residual and the
    // integrated derivatives. Only the constrained pressures are unknown.
    work.pressure.resize(n);
    auto& jac = work.pressure.jac;
    auto& rhs = work.pressure.rhs;
    auto& base = work.base;
    auto& plus = work.plus;
    auto& minus = work.minus;
    auto& origin = work.origin;
    base = y.p;
    plus.resize(n);
    minus.resize(n);
    origin.resize(n);
    auto residual = [&](std::vector<double>& r) {
        rk_rates(y, dy, h, work);
        double norm = 0;
        for (std::size_t k=0; k<n; ++k) {
            const auto i = constrained[k];
            const auto& u = cfg_.nodes[i];
            const double source = work.supply.empty() ? u.qsource : work.supply[i];
            r[k] = u.activation == Activation::junction ? -source-dy.v[i] :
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
        detail::linear_solve(jac,rhs,work.pressure.scale);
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

// Only the accepted state is returned. Keep trial derivatives in this run's workspace.
void Network::rk_step(double time, double h, const State& old, detail::Stepper& work) const {
    auto& y = work.next;
    y.p.resize(old.p.size());  // all pressures are reconstructed by rk_stage
    y.v = old.v;
    y.q = old.q;
    y.motion = old.motion;
    y.qmean.resize(links_.size());
    y.qforward.resize(links_.size());
    if (h == 0) {
        rk_stage(time, work.cycle_end, 0, h, y, work.slopes[0], work);
        y.qmean = y.q;
        for (std::size_t j = 0; j < links_.size(); ++j)
            y.qforward[j] = std::max(0.0, y.q[j]);
    } else {
        auto stage = [&](const State& slope, double dt, State& next) {
            for (auto member : {&State::v, &State::q, &State::motion}) {
                auto& z = y.*member;
                for (std::size_t i = 0; i < z.size(); ++i)
                    z[i] = (old.*member)[i] + dt*(slope.*member)[i];
            }
            const double phase = work.cycle_end == time ? time-h+dt : work.cycle_end-(h-dt);
            rk_stage(time-h+dt, phase, h-dt, h, y, next, work);
        };
        auto& [k1, k2, k3, k4] = work.slopes;
        rk_stage(time-h, work.cycle_end-h, h, h, y, k1, work);
        if (work.rk_sample) work.rk_sample(y, k1, h/6);
        const double start_rate = work.source_rate;
        stage(k1, h/2, k2);
        if (work.rk_sample) work.rk_sample(y, k2, h/3);
        const double mid_rate = work.source_rate;
        stage(k2, h/2, k3);
        if (work.rk_sample) work.rk_sample(y, k3, h/3);
        stage(k3, h, k4);
        if (work.rk_sample) work.rk_sample(y, k4, h/6);
        // Both midpoint stages have identical prescribed sources. Save the
        // quadrature before the final algebraic reconstruction at time.
        work.source_mean = (start_rate + 4*mid_rate + work.source_rate)/6;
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
        rk_stage(time, work.cycle_end, 0, h, y, work.slopes[0], work);
    }
    for (std::size_t i = 0; i < y.v.size(); ++i) {
        if (!std::isfinite(y.v[i]) || y.v[i] < -1e-9)
            throw std::runtime_error("Invalid RK4 state at t=" + std::to_string(time) +
                ". Volume at " + cfg_.nodes[i].name + " is " + std::to_string(y.v[i]) +
                " mL. Check parameters and decrease dt.");
    }
    for (auto member : {&State::q, &State::p, &State::motion, &State::qmean, &State::qforward})
        for (double x : y.*member)
            if (!std::isfinite(x))
                throw std::runtime_error("Invalid RK4 state at t=" + std::to_string(time) +
                                         ". Check parameters and decrease dt.");
}

} // namespace eon::cardio
