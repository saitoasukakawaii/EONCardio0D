#include <eoncardio0d/core.hpp>

#include "mynard.hpp"
#include "branch_laws.hpp"
#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <utility>

namespace eon::cardio {
namespace {
using Vec = std::vector<double>;

bool finite(double x) { return std::isfinite(x); }
} // namespace

double detail::interpolate(const PeriodicBoundary& wave, double time, double lag) {
    const auto& points = wave.samples;
    const auto right = std::upper_bound(points.begin(), points.end(), lag,
        [time](double x, const BoundaryPoint& p) { return time-p.time_s < x; });
    if (right == points.begin()) return points.front().value;
    if (right == points.end()) return points.back().value;
    const auto& left = *(right-1);
    const double f = std::clamp(((time-left.time_s)-lag)/(right->time_s-left.time_s), 0., 1.);
    // Opposite-sign endpoints can have a non-representable difference.
    if (std::signbit(left.value) != std::signbit(right->value))
        return (1-f)*left.value + f*right->value;
    return left.value + f*(right->value-left.value);
}

void detail::Stepper::sample_boundaries(const Network& net, double t, double stage_lag, State& stage) {
    const auto& cfg = net.cfg_;
    if (cfg.boundaries.empty()) return;
    exterior.resize(cfg.nodes.size());
    supply.resize(cfg.nodes.size());
    for (std::size_t i = 0; i < cfg.nodes.size(); ++i) {
        exterior[i] = cfg.nodes[i].pext;
        supply[i] = cfg.nodes[i].qsource;
    }
    const double period = 60./cfg.hr;
    double phase = std::fmod(t, period);
    if (phase < 0) phase += period;
    for (std::size_t j = 0; j < cfg.boundaries.size(); ++j) {
        const auto i = net.boundary_targets_[j];
        const auto& wave = cfg.boundaries[j];
        const double x = wave.clock == BoundaryClock::absolute ?
            interpolate(wave, absolute_end, remaining+stage_lag) : interpolate(wave, phase);
        switch (wave.kind) {
        case BoundaryKind::pressure: exterior[i] = x; break;
        case BoundaryKind::reference: exterior[i] += x; break;
        case BoundaryKind::injection:
        case BoundaryKind::flow: supply[i] = x; break;
        case BoundaryKind::transfer: stage.q[i] = x; break;
        }
    }
    source_rate = std::accumulate(supply.begin(), supply.end(), 0.);
    if (!std::isfinite(source_rate)) throw std::runtime_error("Boundary supply overflow");
}

void detail::Stepper::step(const Network& net, double t, double h, const State& old) {
    net.check_step(t, h, old);
    const auto& cfg = net.cfg_;
    auto advance = [&](double end, double dt, const State& state) {
        if (cfg.rk4) {
            net.rk_step(end, dt, state, *this);
        } else {
            net.solve(end, dt, state, false, *this);
            if (!cfg.boundaries.empty()) {
                next.qforward.resize(next.q.size());
                for (std::size_t j = 0; j < next.q.size(); ++j) {
                    if (!cfg.branches[j].prescribed_flow) next.qmean[j] = next.q[j];
                    next.qforward[j] = std::max(0., next.qmean[j]);
                }
            }
        }
        if (accepted) accepted(state, next, dt);
    };
    const auto& knots = net.boundary_times_;
    const auto& absolute = net.absolute_times_;
    cycle_end = t;
    absolute_end = t;
    remaining = 0;
    if (knots.empty() && absolute.empty() && !cfg.cuff_protocol && cfg.rk4_substeps == 1)
        return advance(t, h, old);

    // Construct the union of subdivisions and waveform knots in [0,h].
    // At a large t the rounded absolute endpoints may still be distinct
    // but their difference need not equal h. Use offsets for quadrature.
    const double period = 60./cfg.hr;
    const double ulps = 8*std::numeric_limits<double>::epsilon();
    const double eps = ulps*std::max(h, std::min(t,period));
    const double clock_eps = ulps*std::max(t,h);
    const double begin = t-h;
    int subdivision = 1;
    if (cfg.rk4_substeps > 1 && !(h/cfg.rk4_substeps > 2*clock_eps))
        throw std::invalid_argument("Unrepresentable RK4 substeps on this clock");
    if (!(begin < t)) throw std::invalid_argument("Unrepresentable waveform step");
    const double phase_end = std::fmod(t,period);
    auto phase_at = [&](double offset) {
        const double remaining = h-offset;
        const double x = phase_end-(remaining < period ? remaining : std::fmod(remaining,period));
        return x < 0 ? x+period : x;
    };
    auto next_cut = [&](double start) {
        double cut = h;
        // Form the union with waveform knots. A knot inside the interval
        // leaves all subsequent regular subdivision times unchanged.
        while (subdivision < cfg.rk4_substeps) {
            const double x = h*(static_cast<double>(subdivision)/cfg.rk4_substeps);
            if (x > start+eps) {
                cut = x;
                break;
            }
            ++subdivision;
        }
        if (!knots.empty()) {
            const double phase = phase_at(start);
            auto it = std::upper_bound(knots.begin(), knots.end(), phase + eps);
            const double delta = it == knots.end() ? (period-phase)+knots.front() : *it-phase;
            cut = std::min(cut, start + delta);
        }
        if (!absolute.empty()) {
            auto offset = [h,t](double x) { return h-(t-x); };
            const auto it = std::upper_bound(absolute.begin(), absolute.end(), start+eps,
                [&](double x, double knot) { return x < offset(knot); });
            if (it != absolute.end()) cut = std::min(cut, offset(*it));
        }
        if (cfg.cuff_protocol) {
            // Inflation, hold and release occur once in absolute time.
            const auto& p = *cfg.cuff_protocol;
            const double peak = p.start_s+p.inflate_s;
            for (double x : {p.start_s, peak, peak+p.hold_s, p.end()}) {
                const double offset = h-(t-x);
                if (offset > start+clock_eps && offset < cut) cut = offset;
            }
        }
        if (!(cut > start)) throw std::invalid_argument("Unrepresentable waveform time");
        return cut < h-eps ? cut : h;
    };
    double start = 0;
    double end = next_cut(start);
    // A one-shot cuff protocol alone need not change the activation
    // clock on any interval that does not actually cross a switch.
    if (end == h && knots.empty()) return advance(t, h, old);
    cycle_end = phase_end;
    if (end == h) return advance(t, h, old);

    mean.assign(old.q.size(), 0.);
    forward.assign(old.q.size(), 0.);
    double source = 0;
    const State* previous = &old;
    for (;;) {
        const double dt = end-start;
        cycle_end = phase_at(end);
        remaining = h-end;
        advance(end == h ? t : t-(h-end), dt, *previous);
        const double weight = dt/h;
        for (std::size_t j = 0; j < old.q.size(); ++j) {
            mean[j] += weight*next.qmean[j];
            forward[j] += weight*next.qforward[j];
        }
        source += weight*source_mean;
        if (end == h) break;
        std::swap(intermediate, next);
        previous = &intermediate;
        start = end;
        end = next_cut(start);
    }
    next.qmean.swap(mean);
    next.qforward.swap(forward);
    source_mean = source;
}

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
    const double T = 60/cfg_.hr;
    double x = std::fmod(t,T);
    if (x < 0) x += T;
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
    detail::Stepper work;
    for (const auto& e : cfg_.branches) state.q.push_back(e.qinit);
    work.sample_boundaries(*this, 0, 0, state);
    elastance(0, state.p);
    for (std::size_t i = 0; i < cfg_.nodes.size(); ++i) {
        const auto& u = cfg_.nodes[i];
        const double pext = work.exterior.empty() ? u.pext : work.exterior[i];
        state.p[i] = pext + state.p[i]*(u.vinit-u.v0);
        state.v.push_back(u.vinit);
    }
    state.motion.resize(n_motion_);
    std::size_t angle = 0;
    for (const auto& b : cfg_.branches) if (b.kp > 0) {
        state.motion[angle] = b.min_angle;
        angle += 2;
    }
    auto z = zeta_offset_;
    for (const auto& b : cfg_.branches) if (b.dynamic_valve)
        state.motion[z++] = b.dynamic_valve->zeta0;
    for (auto j : stage_only_) state.motion[z++] = state.q[j];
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
            ((cfg_.nodes[i].activation == Activation::pressure ||
              cfg_.nodes[i].activation == Activation::junction) && old.v[i] != 0))
            throw std::invalid_argument("Invalid input pressure or volume at " + cfg_.nodes[i].name);
    for (double x : old.motion)
        if (!finite(x)) throw std::invalid_argument("Nonfinite mechanical state");
    auto raw = n_motion_ - stage_only_.size();
    for (auto j : stage_only_)
        if (old.q[j] != std::max(0.,old.motion[raw++]))
            throw std::invalid_argument("Inconsistent valve flow and coordinate at " + cfg_.branches[j].name);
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

// Hines (1984), doi:10.1016/0020-7101(84)90008-4, tree elimination.
// Represent each reduced row by its shunt to a pressure reference and
// the branch to its parent. A child with shunt d and edge g contributes
// g*d/(g+d) to the parent. This avoids subtracting almost equal diagonals
// next to a very low resistance. Fixed rows prescribe their own correction.
void Network::solve_tree(bool initializing, detail::Stepper& work) const {
    auto& rhs = work.pressure.rhs;
    auto& shunt = work.shunt;
    const auto fixed = [&](std::size_t i) {
        const auto a = cfg_.nodes[i].activation;
        return a == Activation::pressure || (initializing && a != Activation::junction);
    };
    for (auto it = tree_.rbegin(); it != tree_.rend(); ++it) {
        const auto [i,p,j] = *it;
        if (i == p || fixed(p)) continue;
        const double g = work.conductance[j];
        if (fixed(i)) {
            shunt[p] += g;
            rhs[p] += g*rhs[i];
        } else {
            const double d = shunt[i], pivot = d+g;
            if (!(pivot > 0 && finite(pivot)))
                throw std::runtime_error("Invalid tree pivot at " + cfg_.nodes[i].name);
            shunt[p] += g < d ? g*(d/pivot) : d*(g/pivot);
            rhs[p] += (g/pivot)*rhs[i];
        }
    }
    for (const auto& edge : tree_) {
        const auto [i,p,j] = edge;
        if (!fixed(i)) {
            const double g = i == p ? 0. : work.conductance[j];
            const double pivot = shunt[i]+g;
            if (!(pivot > 0 && finite(pivot)))
                throw std::runtime_error("Invalid tree pivot at " + cfg_.nodes[i].name);
            rhs[i] = rhs[i]/pivot + (g/pivot)*rhs[p];
        }
        if (!finite(rhs[i])) throw std::runtime_error("Invalid tree pressure correction");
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
    elastance(work.cycle_end, E);
    work.sample_boundaries(*this, work.cycle_end, 0, y);
    work.source_mean = work.source_rate;
    if (!initializing && !cfg_.boundaries.empty()) {
        y.qmean.resize(links_.size());
        // On a knot-free interval prescribed transfers and absolute
        // injections are linear. Periodic injections retain BE endpoint sampling.
        // Integrate that known part exactly, keeping q(end) in the
        // endpoint pressure law, including viscosity. The remaining
        // backward Euler update starts from this shifted volume:
        // V* = V(old) + h*(inflow(mean) - inflow(end)).
        work.mean_supply.clear();
        const double period = 60./cfg_.hr;
        double phase = std::fmod(work.cycle_end-h, period);
        if (phase < 0) phase += period;
        for (std::size_t k = 0; k < cfg_.boundaries.size(); ++k) {
            const auto& wave = cfg_.boundaries[k];
            const bool absolute = wave.clock == BoundaryClock::absolute;
            if (wave.kind != BoundaryKind::transfer &&
                !(absolute && wave.kind == BoundaryKind::injection)) continue;
            const double start = absolute ? detail::interpolate(wave, work.absolute_end, work.remaining+h)
                                          : detail::interpolate(wave, phase);
            const auto j = boundary_targets_[k];
            if (wave.kind == BoundaryKind::injection) {
                if (work.mean_supply.empty()) work.mean_supply = work.supply;
                work.mean_supply[j] = .5*start + .5*work.supply[j];
                y.v[j] += h*(work.mean_supply[j]-work.supply[j]);
                continue;
            }
            const auto [a,b] = links_[j];
            y.qmean[j] = .5*start + .5*y.q[j];
            const double correction = h*(y.qmean[j]-y.q[j]);
            if (cfg_.nodes[a].ep > 0) y.v[a] -= correction;
            if (cfg_.nodes[b].ep > 0) y.v[b] += correction;
        }
        if (!work.mean_supply.empty()) {
            work.source_mean = std::accumulate(work.mean_supply.begin(), work.mean_supply.end(), 0.);
            if (!finite(work.source_mean)) throw std::runtime_error("Mean supply overflow");
        }
    }
    if (!work.exterior.empty())
        for (std::size_t i = 0; i < n; ++i)
            if (cfg_.nodes[i].activation == Activation::pressure) y.p[i] = work.exterior[i];
    auto& [jac, rhs, scale] = work.pressure;
    const bool tree = uses_tree_solver();
    if (tree) {
        rhs.resize(n);
        work.conductance.resize(links_.size());
        work.shunt.resize(n);
    } else work.pressure.resize(n);
    auto& out = work.out;
    auto& denom = work.denom;
    out.resize(n);
    denom.resize(n);
    const double tolerance = initializing ? 1e-9 : 1e-8;
    const int limit = initializing ? 40 : 30;
    for (int iter = 0; iter < limit; ++iter) {
        if (tree) std::fill(work.shunt.begin(), work.shunt.end(), 0.);
        else std::fill(jac.begin(), jac.end(), 0.);
        std::fill(out.begin(), out.end(), 0);
        // Each local branch stamps B*q and the four entries of B*diag(g)*B^T.
        for (std::size_t j = 0; j < links_.size(); ++j) {
            const auto [a,b] = links_[j];
            const auto& e = cfg_.branches[j];
            const auto [q,g] = e.prescribed_flow ? Flow{y.q[j], 0} :
                flow(e, y.p[a]-y.p[b], old.q[j], h, initializing);
            y.q[j] = q;
            out[a] += q;
            out[b] -= q;
            if (tree) {
                work.conductance[j] = g;
                continue;
            }
            jac[a*n+a] += g;
            jac[b*n+b] += g;
            jac[a*n+b] -= g;
            jac[b*n+a] -= g;
        }
        double norm = 0;
        for (std::size_t i = 0; i < n; ++i) {
            const auto& u = cfg_.nodes[i];
            const double visc = u.s + u.slope*y.p[i];
            const double pext = work.exterior.empty() ? u.pext : work.exterior[i];
            const double source = work.supply.empty() ? u.qsource : work.supply[i];
            if (u.activation == Activation::passive) out[i] -= source;
            const double delta = y.p[i] - (pext + E[i]*(y.v[i]-u.v0));
            if (u.activation == Activation::pressure) {
                // Replace only the reservoir equation. Keep its neighbours' flow derivatives.
                rhs[i] = pext - y.p[i];
                if (!tree) {
                    std::fill_n(jac.begin() + i*n, n, 0.0);
                    jac[i*n+i] = 1;
                }
            } else if (u.activation == Activation::junction) {
                rhs[i] = source - out[i];
            } else if (initializing) {
                // Vinit and inertial flows fixed. Solve the remaining algebraic laws.
                rhs[i] = -(delta + visc*out[i]);
                if (!tree) {
                    for (std::size_t j = 0; j < n; ++j) jac[i*n+j] *= visc;
                    jac[i*n+i] += 1 + u.slope*out[i];
                }
            } else {
                // r = (V_new - V*)/h, with E evaluated at the NEW time.
                denom[i] = h*E[i] + visc;
                if (!finite(denom[i]) || denom[i] <= 0)
                    throw std::runtime_error("Singular storage law at " + u.name);
                const double rate = delta / denom[i];
                rhs[i] = -(rate + out[i]);
                if (tree) work.shunt[i] = 1/denom[i];
                else jac[i*n+i] += (1-u.slope*rate)/denom[i];
            }
            if (!finite(rhs[i])) throw std::runtime_error("Nonfinite residual at " + u.name);
            // A small h*E magnifies pressure roundoff in the rate residual.
            // After a correction, test the original pressure law too. Only
            // an exactly representable match can bypass the rate threshold.
            if (iter && !initializing && u.ep > 0 && std::abs(rhs[i]) >= tolerance &&
                y.p[i] == (pext + E[i]*(y.v[i]-u.v0)) - denom[i]*out[i])
                continue;
            norm = std::max(norm, std::abs(rhs[i]));
        }
        if (norm < tolerance) {
            for (std::size_t i = 0; i < n; ++i) {
                const auto& u = cfg_.nodes[i];
                if (!initializing && u.ep > 0)
                    y.v[i] -= h*out[i];
                // As in RK4, require 1 - slope*dV/dt > 0 for the physical root.
                if (!finite(y.v[i]) || y.v[i] < -1e-9 || u.s+u.slope*y.p[i] < -1e-12 ||
                    1 + u.slope*out[i] <= 0)
                    throw std::runtime_error("Invalid volume or viscosity at " + u.name);
            }
            return;
        }
        if (tree) solve_tree(initializing, work);
        else detail::linear_solve(jac, rhs, scale);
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
