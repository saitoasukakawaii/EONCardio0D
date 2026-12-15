#include <eoncardio0d/cardio.hpp>

#include "mynard.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace eon::cardio {
namespace {
using Vec = std::vector<double>;

bool finite(double x) { return std::isfinite(x); }

void require(bool condition, const std::string& message) {
    if (!condition) throw std::invalid_argument(message);
}

void check_name(const std::string& name) {
    require(!name.empty() && name.find_first_of(",\"\n\r") == std::string::npos &&
            name.find('\0') == std::string::npos, "Invalid node or branch name: " + name);
}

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
    const double q = e.k == 0 ? z/d : z/(0.5*d + std::hypot(0.5*d, std::sqrt(e.k)*std::sqrt(std::abs(z))));
    const double tangent = 1/(d + 2*e.k*std::abs(q));
    if (!finite(q) || !finite(tangent) || tangent <= 0)
        throw std::runtime_error("Invalid flow on branch " + e.name);
    return {q, tangent};
}
} // namespace

Network::Network(Config config) : cfg_(std::move(config)) {
    const auto n = cfg_.nodes.size();
    require(n > 0 && n <= Vec{}.max_size()/n, "Invalid network size");
    require(finite(cfg_.hr) && cfg_.hr > 0 && finite(60/cfg_.hr), "Invalid heart rate");
    std::unordered_map<std::string, std::size_t> index;
    if (cfg_.cuff_protocol) cfg_.cuff_protocol->validate();
    bool has_cuff = false;
    hill_norm_.resize(n, 1.0);
    std::vector<std::size_t> connected;
    std::vector<std::vector<std::size_t>> adjacent(n);
    for (std::size_t i = 0; i < n; ++i) {
        const auto& u = cfg_.nodes[i];
        check_name(u.name);
        if (u.cuff_wall) {
            has_cuff = true;
            u.cuff_wall->validate();
            require(cfg_.rk4 && cfg_.cuff_protocol && u.activation == Activation::passive &&
                    u.s == 0 && u.slope == 0 && u.beta == 0 && u.v0 > 0 &&
                    u.vinit > 0 && u.vinit/u.v0 < u.cuff_wall->limit(),
                    "CuffSegment requires RK4, Cuff and valid volumes: " + u.name);
        }
        require(index.emplace(u.name, i).second, "Duplicate pressure node: " + u.name);
        for (double x : {u.ep, u.ea, u.vinit, u.v0, u.pext, u.s, u.slope})
            require(finite(x), "Nonfinite parameter at " + u.name);
        require(finite(u.beta) && (u.beta==0 || (u.beta>0 && cfg_.rk4 &&
                u.activation==Activation::passive && u.beta*u.ep*(u.vinit-u.v0)<1)),
                "Exponential C needs RK4, positive beta and beta*(Vinit-V0)<C: " + u.name);
        require(finite(u.pactive) && (u.pactive==0 || (cfg_.rk4 &&
                u.activation==Activation::cosine && u.ea>0 && u.pactive>=0)),
                "Pactive needs RK4 and a cosine chamber with positive Ea: " + u.name);
        require(finite(u.qsource) && (u.qsource==0 || u.activation==Activation::junction),
                "External flow requires a Junction: " + u.name);
        if (u.activation == Activation::two_hill) {
            const double T = 60/cfg_.hr;
            for (double x : {u.tau1, u.tau2, u.m1, u.m2})
                require(finite(x) && x > 0, "Invalid two_hill parameter at " + u.name);
            require(u.start >= 0 && u.start < T && u.ks == 0 && u.kappa == 0 && u.mu_av == 0,
                    "two_hill needs independent chambers and valid onset: " + u.name);
            hill_norm_[i] = detail::peak_hill(T, u);
        }
        if (u.activation == Activation::mynard) {
            const double T = 60/cfg_.hr;
            for (double x : {u.tau1, u.tau2, u.m1, u.m2, u.kappa})
                require(finite(x) && x > 0, "Invalid Hill or septal parameter at " + u.name);
            require(cfg_.rk4 && u.s == 0 && u.slope == 0 && u.pext == 0 && u.start >= 0 && u.start < T &&
                    finite(u.ks) && u.ks >= 0 && finite(u.mu_av) && u.mu_av >= 0,
                    "Mynard chambers need RK4, valid onset and nonnegative Ks and muAV: " + u.name);
            hill_norm_[i] = detail::peak_hill(T, u);
        }
        if (u.activation == Activation::mixed_cosine) {
            const double period = 60/cfg_.hr;
            require(cfg_.rk4 && u.s == 0 && u.slope == 0 &&
                    finite(u.start) && u.start >= 0 && u.start < period &&
                    finite(u.rise) && u.rise > 0 && finite(u.fall) && u.fall > 0 &&
                    u.rise + u.fall <= period && u.transition == 0 && u.relaxation == 0 &&
                    finite(u.passive_amplitude) && u.passive_amplitude > 0 &&
                    finite(u.passive_exponent) && u.passive_exponent > 0 &&
                    finite(u.ea) && u.ea > 0 &&
                    u.ep == u.passive_amplitude*u.passive_exponent,
                    "Invalid mixed_cosine chamber (requires RK4): " + u.name);
        }
        if (u.activation == Activation::cosine_exp) {
            const double period = 60/cfg_.hr;
            require(cfg_.rk4 && u.s == 0 && u.slope == 0 &&
                    finite(u.start) && u.start >= 0 && u.start < period &&
                    finite(u.rise) && u.rise > 0 && finite(u.transition) &&
                    u.transition >= u.rise && u.transition <= 2*u.rise &&
                    u.transition < period && finite(u.relaxation) && u.relaxation > 0 &&
                    finite(u.passive_amplitude) && u.passive_amplitude > 0 &&
                    finite(u.passive_exponent) && u.passive_exponent > 0 &&
                    finite(u.ea) && u.ea > 0 &&
                    u.ep == u.passive_amplitude*u.passive_exponent,
                    "Invalid cosine_exp chamber (requires RK4): " + u.name);
        }
        if (u.activation == Activation::cosine) {
            const double period = 60/cfg_.hr;
            require(u.start >= 0 && u.start < period && u.rise > 0 && u.fall > 0 &&
                    u.rise + u.fall <= period, "Invalid cosine timing at " + u.name);
        }
        if (u.activation == Activation::junction) {
            require(u.ep == 0 && u.ea == 0 && u.vinit == 0 && u.v0 == 0 && u.pext == 0 &&
                    u.s == 0 && u.slope == 0, "Junction cannot have storage: " + u.name);
        } else if (u.activation == Activation::pressure) {
            require(u.ep == 0 && u.ea == 0 && u.vinit == 0 && u.v0 == 0 &&
                    u.s == 0 && u.slope == 0, "Prescribed pressure cannot store blood: " + u.name);
            connected.push_back(i);
        } else {
            require(u.ep > 0 && u.ea >= 0 && u.vinit >= 0 && u.v0 >= 0 &&
                    u.s >= 0 && u.slope >= 0, "Invalid storage at " + u.name);
            require(u.activation != Activation::passive || u.ea == 0, "Passive node with active amplitude");
            connected.push_back(i);
        }
    }
    require(!cfg_.cuff_protocol || has_cuff, "Cuff requires at least one CuffSegment");
    std::unordered_set<std::string> names;
    for (const auto& e : cfg_.branches) {
        check_name(e.name);
        const auto column = e.name.rfind("Q_",0) == 0 ? e.name.substr(2) : e.name;
        require(names.insert(column).second, "Duplicate flow column: " + e.name);
        require(e.from != e.to && index.count(e.from) && index.count(e.to),
                "Invalid branch endpoints: " + e.from + " -> " + e.to);
        for (double x : {e.cq, e.kp, e.kf, e.kb, e.kv, e.min_angle, e.stop, e.reference})
            require(finite(x) && x >= 0, "Invalid orifice coefficient on " + e.name);
        if (e.cq > 0)
            require(cfg_.rk4 && !e.valve && e.r == 0 && e.l == 0 && e.k == 0,
                    "Orifice and Leaflet require RK4 and no series impedance: " + e.name);
        if (e.kp > 0) {
            require(e.cq > 0 && e.stop > e.min_angle && e.stop <= e.reference &&
                    e.reference <= 1.570796326794897 && std::cos(e.reference) < 1,
                    "Leaflet requires 0 <= min_deg < max_deg <= ref_deg <= 90 on " + e.name);
            n_motion_ += 2;
        } else {
            require(e.kf == 0 && e.kb == 0 && e.kv == 0 && e.min_angle == 0 && e.stop == 0 && e.reference == 0,
                    "Unexpected leaflet coefficients on " + e.name);
        }
        if (e.dynamic_valve || e.bed)
            require(cfg_.rk4 && !(e.dynamic_valve && e.bed) && !e.valve &&
                    e.cq == 0 && e.r == 0 && e.l == 0 && e.k == 0,
                    "MynardValve and Bed require RK4 without additional impedance: " + e.name);
        if (e.dynamic_valve) {
            const auto& w = *e.dynamic_valve;
            for (double x : {w.amax, w.length, w.rho, w.kvo, w.kvc})
                require(finite(x) && x > 0, "Invalid MynardValve parameter: " + e.name);
            require(w.amin >= 0 && w.amin < w.amax && w.zeta0 >= 0 && w.zeta0 <= 1 &&
                    (w.amin > 0 || w.zeta0 > 0 || e.qinit == 0),
                    "Invalid area, opening or initial flow: " + e.name);
        }
        if (e.bed) {
            const auto& bed = *e.bed;
            require(finite(bed.r0) && bed.r0 > 0 && finite(bed.ptm0) && finite(bed.pzf) &&
                    finite(bed.pext) && bed.ptm0 > bed.pzf, "Invalid Bed reference: " + e.name);
        }
        require(finite(e.r) && finite(e.l) && finite(e.k) && finite(e.qinit) &&
                e.r >= 0 && e.l >= 0 && e.k >= 0 && (e.r > 0 || e.l > 0 || e.cq > 0 || e.dynamic_valve || e.bed) &&
                (e.l > 0 || e.dynamic_valve || e.qinit == 0) && (!e.valve || e.qinit >= 0),
                "Invalid coefficients or initial flow on " + e.name);
        const auto a = index.at(e.from), b = index.at(e.to);
        if (e.cuff_resistor)
            require(cfg_.nodes[a].cuff_wall.has_value() != cfg_.nodes[b].cuff_wall.has_value() &&
                    e.r > 0 && !e.valve && e.k == 0 && e.l == 0,
                    "Cuff resistor requires one cuff endpoint and pure resistance");
        if (cfg_.nodes[a].activation == Activation::junction ||
            cfg_.nodes[b].activation == Activation::junction)
            require(e.l == 0 && !e.valve && e.r > 0, "Junction requires positive static R branches");
        links_.push_back({a,b});
        adjacent[a].push_back(b);
        adjacent[b].push_back(a);
    }
    std::unordered_set<std::string> kg_names, paired;
    for (const auto& d : cfg_.diaphragms) {
        check_name(d.name);
        require(cfg_.rk4 && kg_names.insert(d.name).second &&
                index.count(d.atrium) && index.count(d.ventricle) &&
                cfg_.nodes[index.at(d.atrium)].activation != Activation::pressure &&
                cfg_.nodes[index.at(d.ventricle)].activation != Activation::pressure &&
                cfg_.nodes[index.at(d.atrium)].activation != Activation::cosine_exp &&
                cfg_.nodes[index.at(d.ventricle)].activation != Activation::cosine_exp &&
                cfg_.nodes[index.at(d.atrium)].activation != Activation::mixed_cosine &&
                cfg_.nodes[index.at(d.ventricle)].activation != Activation::mixed_cosine &&
                paired.insert(d.atrium).second && paired.insert(d.ventricle).second,
                "Invalid diaphragm pair or integrator: " + d.name);
        for (double x : {d.mass, d.area, d.ke, d.kf, d.ksta, d.kstv})
            require(finite(x) && x >= 0, "Invalid diaphragm coefficient on " + d.name);
        require(d.mass > 0 && d.area > 0, "Require positive diaphragm mass and area");
        kg_links_.push_back({index.at(d.atrium), index.at(d.ventricle)});
        n_motion_ += 2;
    }
    zeta_offset_ = n_motion_;
    for (const auto& b : cfg_.branches) if (b.dynamic_valve) ++n_motion_;
    // A chamber belongs to one mechanical model. Its vascular connections
    // remain independent of the order in which the four slots are declared.
    cardiac_index_.assign(n, n);
    for (const auto& d : cfg_.hearts) {
        check_name(d.name);
        require(cfg_.rk4 && kg_names.insert(d.name).second &&
                finite(d.kpc) && d.kpc >= 0 && finite(d.vpc0) && d.vpc0 > 0 &&
                finite(d.phi) && d.phi > 0 && finite(d.vextra) && d.vextra >= 0,
                "Invalid pericardial parameters, name or integrator: " + d.name);
        for (const auto& name : {d.la, d.ra, d.lv, d.rv}) {
            require(index.count(name) && paired.insert(name).second,
                    "Missing or multiply coupled chamber: " + name);
            const auto i = index.at(name);
            require(cfg_.nodes[i].activation == Activation::mynard &&
                    (cardiac_.size()%4 < 2 || cfg_.nodes[i].mu_av == 0),
                    "Expected mynard chamber with zero ventricular muAV: " + name);
            cardiac_index_[i] = cardiac_.size();
            cardiac_.push_back(i);
        }
    }
    for (std::size_t i=0; i<n; ++i)
        if (cfg_.nodes[i].activation == Activation::mynard)
            require(cardiac_index_[i] < n, "No MynardHeart for " + cfg_.nodes[i].name);
    // A floating component of junctions has no absolute pressure reference.
    std::vector<bool> seen(n, false);
    for (auto i : connected) seen[i] = true;
    for (std::size_t k = 0; k < connected.size(); ++k)
        for (const auto j : adjacent[connected[k]])
            if (!seen[j]) { seen[j] = true; connected.push_back(j); }
    require(connected.size() == n, "Every junction component needs storage or a pressure reference");
    prepare_coronary();
    (void)elastance(0);
}

std::vector<double> Network::elastance(double t) const {
    // Liang et al. 2014, equations 5, 6, 9 and 10. Time in seconds.
    constexpr double pi = 3.14159265358979323846;
    const double T = 60/cfg_.hr, x = std::fmod(t,T);
    const double tv = 0.714*(-0.33*T*T + 0.69*T + 0.029), ta = 0.6*tv;
    const double tau = (30.2*std::exp(-cfg_.hr/81.2) + 31.4)*0.001;
    Vec result;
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
    return result;
}

State Network::initial() const {
    State state;
    state.p = elastance(0);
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
    if (cfg_.rk4) return rk_step(0, 0, state);
    return solve(0, 0, state, true);
}

State Network::step(double t, double h, const State& old) const {
    const auto n = cfg_.nodes.size();
    if (!(finite(t) && t >= 0 && finite(h) && h > 0))
        throw std::invalid_argument("Invalid time or step length");
    if (old.p.size() != n || old.v.size() != n || old.q.size() != links_.size())
        throw std::invalid_argument("State dimensions do not match this network");
    for (std::size_t i = 0; i < n; ++i)
        if (!finite(old.p[i]) || !finite(old.v[i]) || old.v[i] < -1e-9 ||
            (cfg_.nodes[i].ep == 0 && old.v[i] != 0))
            throw std::invalid_argument("Invalid input pressure or volume");
    for (std::size_t j = 0; j < links_.size(); ++j)
        if (!finite(old.q[j]) || (cfg_.branches[j].valve && old.q[j] < 0))
            throw std::invalid_argument("Invalid input flow");
    if (old.motion.size() != n_motion_) throw std::invalid_argument("Invalid mechanical state size");
    for (double x : old.motion)
        if (!finite(x)) throw std::invalid_argument("Nonfinite mechanical state");
    for (auto i = zeta_offset_; i < n_motion_; ++i)
        if (old.motion[i] < 0 || old.motion[i] > 1)
            throw std::invalid_argument("Invalid Mynard valve opening");
    if (cfg_.rk4) return rk_step(t, h, old);
    return solve(t, h, old, false);
}

State Network::solve(double time, double h, const State& old, bool initializing) const {
    State y = old;
    const auto n = cfg_.nodes.size();
    const auto E = elastance(time);
    Vec jac(n*n), out(n), rhs(n), scale(n), denom(n);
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
                if (!finite(y.v[i]) || y.v[i] < -1e-9 || u.s+u.slope*y.p[i] < -1e-12)
                    throw std::runtime_error("Invalid volume or viscosity at " + u.name);
            }
            return y;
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
