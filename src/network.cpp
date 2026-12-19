#include <eoncardio0d/core.hpp>

#include "mynard.hpp"
#include "branch_laws.hpp"
#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <utility>

namespace eon::cardio {
namespace {
using Vec = std::vector<double>;

bool finite(double x) { return std::isfinite(x); }

} // namespace

// Small dense systems. Scaled partial pivoting handles the different units
// of pressure equations and zero-storage flow constraints at initialization.
void detail::linear_solve(Vec& a, Vec& b, Vec& scale) {
    const auto n = b.size();
    for (std::size_t i = 0; i < n; ++i) {
        scale[i] = 0;
        for (std::size_t j = 0; j < n; ++j) {
            const double entry = std::abs(a[i*n+j]);
            if (!finite(entry)) throw std::runtime_error("Nonfinite Jacobian entry");
            scale[i] = std::max(scale[i], entry);
        }
        if (scale[i] == 0) throw std::runtime_error("Zero Jacobian row");
    }
    for (std::size_t k = 0; k < n; ++k) {
        auto pivot = k;
        for (auto i = k+1; i < n; ++i) {
            if (std::abs(a[i*n+k])/scale[i] > std::abs(a[pivot*n+k])/scale[pivot])
                pivot = i;
        }
        if (std::abs(a[pivot*n+k]) <= scale[pivot]*std::numeric_limits<double>::epsilon())
            throw std::runtime_error("Singular pressure system");
        if (pivot != k) {
            for (auto j = k; j < n; ++j) std::swap(a[k*n+j], a[pivot*n+j]);
            std::swap(b[k], b[pivot]);
            std::swap(scale[k], scale[pivot]);
        }
        for (auto i = k+1; i < n; ++i) {
            const double mult = a[i*n+k] / a[k*n+k];
            if (mult == 0) continue;
            for (auto j = k+1; j < n; ++j) a[i*n+j] -= mult*a[k*n+j];
            b[i] -= mult*b[k];
        }
    }
    for (auto i = n; i-- > 0;) {
        for (auto j = i+1; j < n; ++j) b[i] -= a[i*n+j]*b[j];
        b[i] /= a[i*n+i];
        if (!finite(b[i])) throw std::runtime_error("Invalid Newton correction");
    }
}

namespace {
struct Flow { double q, tangent; };

// Local elimination of a backward Euler branch, including a unilateral
// momentum constraint. Inertia can sustain flow against a pressure drop.
Flow flow(const Branch& e, double dp, double old_flow, double h, bool initializing) {
    if (initializing && e.l > 0) return {old_flow, 0};
    const double a = initializing ? 0 : e.l/h;
    const double d = e.r + a;
    const double z = dp + a*old_flow;
    if (!finite(d) || !finite(z)) throw std::runtime_error("Overflow on branch " + e.name);
    if (e.valve && z <= 0) return {0, 0};
    const double q = detail::resistive_flow(d, e.k, z);
    const double tangent = 1/(d + 2*e.k*std::abs(q));
    if (!finite(q) || !finite(tangent) || tangent <= 0)
        throw std::runtime_error("Invalid flow on branch " + e.name);
    return {q, tangent};
}
} // namespace

void Network::elastance(double t, Vec& result) const {
    // Liang et al. 2014, equations 5, 6, 9 and 10. Time in seconds.
    constexpr double pi = 3.14159265358979323846;
    const double T = 60/cfg_.hr, x = std::fmod(t,T);
    const double tv = 0.714*(-0.33*T*T + 0.69*T + 0.029), ta = 0.6*tv;
    const double tau = (30.2*std::exp(-cfg_.hr/81.2) + 31.4)*0.001;
    result.clear();
    result.reserve(cfg_.nodes.size());
    for (const auto& u : cfg_.nodes) {
        double activation = 0;
        if (u.activation == Activation::mynard || u.activation == Activation::two_hill) {
            double age = std::fmod(t-u.start, T);
            if (age < 0) age += T;
            if (T-age <= 1e-12*T || age <= 1e-12*T) age = 0;
            activation = detail::hill(age, u)/hill_norm_[result.size()];
        } else if (u.activation == Activation::cosine_exp) {
            double age = std::fmod(t-u.start,T);
            if (age < 0) age += T;
            if (T-age <= 1e-12*T) age = 0;
            if (age <= u.transition)
                activation = 0.5*(1-std::cos(pi*age/u.rise));
            else
                activation = 0.5*(1-std::cos(pi*u.transition/u.rise))*
                             std::exp(-(age-u.transition)/u.relaxation);
        } else if (u.activation == Activation::cosine || u.activation == Activation::mixed_cosine) {
            // Korakianitis & Shi (2006), Eqs. 2-6. Pulses can straddle t=T.
            const double a = x < u.start ? x + (T-u.start) : x-u.start;
            if (a < u.rise) activation = 0.5*(1-std::cos(pi*a/u.rise));
            else if (a < u.rise+u.fall)
                activation = 0.5*(1+std::cos(pi*(a-u.rise)/u.fall));
        } else if (u.activation == Activation::atrium || u.activation == Activation::ventricle) {
            if (!(tv > 0 && tv < T && 2*ta < T && ta+0.05 < T))
                throw std::invalid_argument("Invalid activation timing at this heart rate");
            if (u.activation == Activation::atrium) {
                double a = x - (T - ta - 0.05);
                if (a < 0) a += T;
                if (a < 2*ta) activation = 0.5*(1-std::cos(pi*a/ta));
            } else if (x <= tv) {
                const double angle = pi*x/tv;
                activation = 0.5*(1-std::cos(angle)) + std::exp(-(T-tv)/tau)*std::cos(angle/2);
            } else {
                activation = std::exp(-(x-tv)/tau);
            }
        }
        result.push_back(u.ep + u.ea*activation);
    }
}

State Network::initial() const {
    State state;
    elastance(0, state.p);
    for (std::size_t i = 0; i < cfg_.nodes.size(); ++i) {
        const auto& u = cfg_.nodes[i];
        state.p[i] = u.pext + state.p[i]*(u.vinit-u.v0);
        state.v.push_back(u.vinit);
    }
    for (const auto& e : cfg_.branches) state.q.push_back(e.qinit);
    state.motion.resize(n_motion_);
    std::size_t angle = 0;
    for (const auto& b : cfg_.branches) if (b.kp > 0) {
        state.motion[angle] = b.min_angle;
        angle += 2;
    }
    auto z = zeta_offset_;
    for (const auto& b : cfg_.branches) if (b.dynamic_valve)
        state.motion[z++] = b.dynamic_valve->zeta0;
    detail::Stepper work;
    if (cfg_.rk4) rk_step(0, 0, state, work);
    else solve(0, 0, state, true, work);
    return std::move(work.next);
}

State Network::step(double t, double h, const State& old) const {
    detail::Stepper work;
    work.step(*this, t, h, old);
    return std::move(work.next);
}

void Network::check_step(double t, double h, const State& old) const {
    const auto n = cfg_.nodes.size();
    if (!(finite(t) && t >= 0 && finite(h) && h > 0))
        throw std::invalid_argument("Invalid time or step length");
    if (old.p.size() != n || old.v.size() != n || old.q.size() != links_.size() ||
        old.motion.size() != n_motion_)
        throw std::invalid_argument("State dimensions do not match this network");
    for (std::size_t i = 0; i < n; ++i)
        if (!finite(old.p[i]) || !finite(old.v[i]) || old.v[i] < -1e-9 ||
            (cfg_.nodes[i].ep == 0 && old.v[i] != 0))
            throw std::invalid_argument("Invalid input pressure or volume at " + cfg_.nodes[i].name);
    for (double x : old.motion)
        if (!finite(x)) throw std::invalid_argument("Nonfinite mechanical state");
    // These are accepted states. Only intermediate RK stages may cross a stop.
    std::size_t angle = 0, zeta = zeta_offset_;
    for (std::size_t j = 0; j < links_.size(); ++j) {
        const auto& b = cfg_.branches[j];
        if (!finite(old.q[j]) || (b.valve && old.q[j] < 0))
            throw std::invalid_argument("Invalid input flow at " + b.name);
        if (b.kp > 0) {
            if (old.motion[angle] < b.min_angle || old.motion[angle] > b.stop)
                throw std::invalid_argument("Leaflet angle outside stops at " + b.name);
            angle += 2;
        }
        if (b.dynamic_valve) {
            const double opening = old.motion[zeta++];
            if (opening < 0 || opening > 1 ||
                (opening == 0 && b.dynamic_valve->amin == 0 && old.q[j] != 0))
                throw std::invalid_argument("Invalid Mynard valve opening or flow at " + b.name);
        }
    }
}

void Network::solve(double time, double h, const State& old, bool initializing,
                     detail::Stepper& work) const {
    // Do not inherit RK4-only diagnostics when restarting from another method.
    auto& y = work.next;
    y.p = old.p;
    y.v = old.v;
    y.q.resize(links_.size());
    const auto n = cfg_.nodes.size();
    auto& E = work.elastance;
    elastance(time, E);
    auto& [jac, rhs, scale] = work.pressure;
    work.pressure.resize(n);
    auto& out = work.out;
    auto& denom = work.denom;
    out.resize(n);
    denom.resize(n);
    const double tolerance = initializing ? 1e-9 : 1e-8;
    const int limit = initializing ? 40 : 30;
    for (int iter = 0; iter < limit; ++iter) {
        std::fill(jac.begin(), jac.end(), 0);
        std::fill(out.begin(), out.end(), 0);
        // Each local branch stamps B*q and the four entries of B*diag(g)*B^T.
        for (std::size_t j = 0; j < links_.size(); ++j) {
            const auto [a,b] = links_[j];
            const auto [q,g] = flow(cfg_.branches[j], y.p[a]-y.p[b], old.q[j], h, initializing);
            y.q[j] = q;
            out[a] += q;
            out[b] -= q;
            jac[a*n+a] += g;
            jac[b*n+b] += g;
            jac[a*n+b] -= g;
            jac[b*n+a] -= g;
        }
        double norm = 0;
        for (std::size_t i = 0; i < n; ++i) {
            const auto& u = cfg_.nodes[i];
            const double visc = u.s + u.slope*y.p[i];
            const double delta = y.p[i] - (u.pext + E[i]*(old.v[i]-u.v0));
            if (u.activation == Activation::pressure) {
                // Replace only the reservoir equation. Keep its neighbours' flow derivatives.
                rhs[i] = u.pext - y.p[i];
                std::fill_n(jac.begin() + i*n, n, 0.0);
                jac[i*n+i] = 1;
            } else if (u.activation == Activation::junction) {
                rhs[i] = u.qsource - out[i];
            } else if (initializing) {
                // Vinit and inertial flows fixed. Solve the remaining algebraic laws.
                rhs[i] = -(delta + visc*out[i]);
                for (std::size_t j = 0; j < n; ++j) jac[i*n+j] *= visc;
                jac[i*n+i] += 1 + u.slope*out[i];
            } else {
                // r = (V_new - V_old)/h, with E evaluated at the NEW time.
                denom[i] = h*E[i] + visc;
                if (!finite(denom[i]) || denom[i] <= 0)
                    throw std::runtime_error("Singular storage law at " + u.name);
                const double rate = delta / denom[i];
                rhs[i] = -(rate + out[i]);
                jac[i*n+i] += (1-u.slope*rate)/denom[i];
            }
            if (!finite(rhs[i])) throw std::runtime_error("Nonfinite residual at " + u.name);
            norm = std::max(norm, std::abs(rhs[i]));
        }
        if (norm < tolerance) {
            for (std::size_t i = 0; i < n; ++i) {
                const auto& u = cfg_.nodes[i];
                if (!initializing && u.ep > 0)
                    y.v[i] = old.v[i] - h*out[i];
                // As in RK4, require 1 - slope*dV/dt > 0 for the physical root.
                if (!finite(y.v[i]) || y.v[i] < -1e-9 || u.s+u.slope*y.p[i] < -1e-12 ||
                    1 + u.slope*out[i] <= 0)
                    throw std::runtime_error("Invalid volume or viscosity at " + u.name);
            }
            return;
        }
        detail::linear_solve(jac, rhs, scale);
        double damping = 1;
        if (!initializing) {
            for (std::size_t i = 0; i < n; ++i) {
                const double d = cfg_.nodes[i].slope*rhs[i];
                if (d < 0) damping = std::min(damping, -0.9*denom[i]/d);
            }
        }
        for (std::size_t i = 0; i < n; ++i) y.p[i] += damping*rhs[i];
    }
    throw std::runtime_error(initializing ? "Inconsistent initial conditions" :
                             "Pressure Newton iteration failed at t=" + std::to_string(time));
}

} // namespace eon::cardio
