#include <eoncardio0d/core.hpp>

#include "mynard.hpp"

#include <cmath>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace eon::cardio {
namespace {
using std::isfinite;

void require(bool condition, const char* message, const std::string& name = {}) {
    if (!condition) throw std::invalid_argument(message + name);
}

void check_name(const std::string& name) {
    require(!name.empty() && name.find_first_of(",\"\n\r") == std::string::npos &&
            name.find('\0') == std::string::npos, "Invalid node or branch name: ", name);
}

// Match each activation to its parameters even when callers bypass the file readers.
// Return the peak used to normalize the two Hill-based laws.
double check_activation(const Node& u, bool rk4, double period) {
    const auto kind = u.activation;
    const bool hill = kind == Activation::two_hill || kind == Activation::mynard;
    const bool mixed = kind == Activation::cosine_exp || kind == Activation::mixed_cosine;
    const bool timed = mixed || kind == Activation::cosine;
    if (kind != Activation::mynard)
        require(u.ks == 0 && u.kappa == 0 && u.mu_av == 0,
                "Unexpected Mynard coefficients at ", u.name);
    if (!hill)
        require(u.tau1 == 0 && u.tau2 == 0 && u.m1 == 0 && u.m2 == 0,
                "Unexpected Hill coefficients at ", u.name);
    if (!timed)
        require(u.rise == 0 && u.fall == 0 && (hill || u.start == 0),
                "Unexpected activation timing at ", u.name);
    if (kind != Activation::cosine_exp)
        require(u.transition == 0 && u.relaxation == 0,
                "Unexpected relaxation timing at ", u.name);
    if (mixed) {
        require(rk4 && u.s == 0 && u.slope == 0 && u.ea > 0 &&
                isfinite(u.passive_amplitude) && u.passive_amplitude > 0 &&
                isfinite(u.passive_exponent) && u.passive_exponent > 0 &&
                u.ep == u.passive_amplitude*u.passive_exponent,
                "Invalid mixed chamber law (requires RK4): ", u.name);
    } else {
        require(u.passive_amplitude == 0 && u.passive_exponent == 0,
                "Unexpected passive exponential law at ", u.name);
    }

    switch (kind) {
    case Activation::mynard:
        require(rk4 && u.s == 0 && u.slope == 0 && u.pext == 0 &&
                isfinite(u.kappa) && u.kappa > 0 && isfinite(u.ks) && u.ks >= 0 &&
                isfinite(u.mu_av) && u.mu_av >= 0,
                "Invalid Mynard chamber (requires RK4): ", u.name);
        [[fallthrough]];
    case Activation::two_hill:
        for (double x : {u.tau1, u.tau2, u.m1, u.m2})
            require(isfinite(x) && x > 0, "Invalid Hill parameter at ", u.name);
        require(u.start >= 0 && u.start < period, "Invalid Hill onset at ", u.name);
        return detail::peak_hill(period, u);
    case Activation::cosine_exp:
        require(u.start >= 0 && u.start < period && u.rise > 0 && u.fall == 0 &&
                u.transition >= u.rise && u.transition <= 2*u.rise &&
                u.transition < period && isfinite(u.relaxation) && u.relaxation > 0,
                "Invalid cosine_exp timing at ", u.name);
        break;
    case Activation::mixed_cosine:
    case Activation::cosine:
        require(u.start >= 0 && u.start < period && u.rise > 0 && u.fall > 0 &&
                u.rise + u.fall <= period, "Invalid cosine timing at ", u.name);
        break;
    case Activation::passive:
        require(u.ea == 0, "Passive node with active amplitude: ", u.name);
        break;
    case Activation::pressure:
    case Activation::junction:
    case Activation::atrium:
    case Activation::ventricle:
        break;
    default:
        throw std::invalid_argument("Unknown activation at " + u.name);
    }
    return 1.0;
}

void check_node(const Node& u, const Config& cfg) {
    for (double x : {u.ep, u.ea, u.vinit, u.v0, u.pext, u.s, u.slope})
        require(isfinite(x), "Nonfinite parameter at ", u.name);
    if (u.activation == Activation::junction || u.activation == Activation::pressure) {
        require(u.ep == 0 && u.ea == 0 && u.vinit == 0 && u.v0 == 0 &&
                u.s == 0 && u.slope == 0 && (u.activation == Activation::pressure || u.pext == 0),
                "Invalid pressure or storage at boundary node ", u.name);
    } else {
        require(u.ep > 0 && u.ea >= 0 && u.vinit >= 0 && u.v0 >= 0 &&
                u.s >= 0 && u.slope >= 0, "Invalid storage at ", u.name);
    }
    require(isfinite(u.qsource) && (u.qsource == 0 || u.activation == Activation::junction),
            "External flow requires a Junction: ", u.name);
    require(isfinite(u.beta) && (u.beta == 0 || (u.beta > 0 && cfg.rk4 &&
            u.activation == Activation::passive && u.beta*u.ep*(u.vinit-u.v0) < 1)),
            "Exponential C needs RK4, positive beta and beta*(Vinit-V0)<C: ", u.name);
    require(isfinite(u.pactive) && (u.pactive == 0 || (cfg.rk4 &&
            u.activation == Activation::cosine && u.ea > 0 && u.pactive >= 0)),
            "Pactive needs RK4 and a cosine chamber with positive Ea: ", u.name);
    if (u.cuff_wall) {
        u.cuff_wall->validate();
        require(cfg.rk4 && cfg.cuff_protocol && u.activation == Activation::passive &&
                u.s == 0 && u.slope == 0 && u.beta == 0 && u.v0 > 0 &&
                u.vinit > 0 && u.vinit/u.v0 < u.cuff_wall->limit(),
                "CuffSegment requires RK4, Cuff and valid volumes: ", u.name);
    }
}

void check_branch(const Branch& e, const Node& a, const Node& b, bool rk4) {
    for (double x : {e.cq, e.kp, e.kf, e.kb, e.kv, e.min_angle, e.stop, e.reference})
        require(isfinite(x) && x >= 0, "Invalid orifice coefficient on ", e.name);
    if (e.cq > 0)
        require(rk4 && !e.valve && e.r == 0 && e.l == 0 && e.k == 0,
                "Orifice and Leaflet require RK4 and no series impedance: ", e.name);
    if (e.kp > 0) {
        require(e.cq > 0 && e.stop > e.min_angle && e.stop <= e.reference &&
                e.reference <= 1.570796326794897 && std::cos(e.reference) < 1,
                "Leaflet requires 0 <= min_deg < max_deg <= ref_deg <= 90 on ", e.name);
    } else {
        require(e.kf == 0 && e.kb == 0 && e.kv == 0 && e.min_angle == 0 && e.stop == 0 && e.reference == 0,
                "Unexpected leaflet coefficients on ", e.name);
    }
    if (e.dynamic_valve || e.bed)
        require(rk4 && !(e.dynamic_valve && e.bed) && !e.valve &&
                e.cq == 0 && e.r == 0 && e.l == 0 && e.k == 0,
                "MynardValve and Bed require RK4 without additional impedance: ", e.name);
    if (e.dynamic_valve) {
        const auto& w = *e.dynamic_valve;
        for (double x : {w.amax, w.length, w.rho, w.kvo, w.kvc})
            require(isfinite(x) && x > 0, "Invalid MynardValve parameter: ", e.name);
        require(w.amin >= 0 && w.amin < w.amax && w.zeta0 >= 0 && w.zeta0 <= 1 &&
                (w.amin > 0 || w.zeta0 > 0 || e.qinit == 0),
                "Invalid area, opening or initial flow: ", e.name);
    }
    if (e.bed) {
        const auto& bed = *e.bed;
        require(isfinite(bed.r0) && bed.r0 > 0 && isfinite(bed.ptm0) && isfinite(bed.pzf) &&
                isfinite(bed.pext) && bed.ptm0 > bed.pzf, "Invalid Bed reference: ", e.name);
    }
    require(isfinite(e.r) && isfinite(e.l) && isfinite(e.k) && isfinite(e.qinit) &&
            e.r >= 0 && e.l >= 0 && e.k >= 0 && (e.r > 0 || e.l > 0 || e.cq > 0 || e.dynamic_valve || e.bed) &&
            (e.l > 0 || e.dynamic_valve || e.qinit == 0) && (!e.valve || e.qinit >= 0),
            "Invalid coefficients or initial flow on ", e.name);
    if (e.cuff_resistor)
        require(a.cuff_wall.has_value() != b.cuff_wall.has_value() &&
                e.r > 0 && !e.valve && e.k == 0 && e.l == 0,
                "Cuff resistor requires one cuff endpoint and pure resistance: ", e.name);
    if (a.activation == Activation::junction || b.activation == Activation::junction)
        require(e.l == 0 && !e.valve && e.r > 0, "Junction requires positive static R branches: ", e.name);
}

bool diaphragm_port(const Node& u) {
    return u.ep > 0 && !u.cuff_wall && u.activation != Activation::cosine_exp &&
           u.activation != Activation::mixed_cosine;
}

// Traverse only edges incident to junctions. All other nodes already supply
// a reference pressure, and most configurations have no junctions at all.
void check_junctions(const std::vector<std::vector<std::size_t>>& adjacent,
                     std::vector<std::size_t>& connected) {
    if (adjacent.empty()) return;
    std::vector<bool> seen(adjacent.size(), false);
    for (auto i : connected) seen[i] = true;
    for (std::size_t k = 0; k < connected.size(); ++k)
        for (const auto j : adjacent[connected[k]])
            if (!seen[j]) { seen[j] = true; connected.push_back(j); }
    require(connected.size() == adjacent.size(),
            "Every junction component needs storage or a pressure reference");
}
} // namespace

Network::Network(Config config) : cfg_(std::move(config)) {
    const auto n = cfg_.nodes.size();
    require(n > 0 && n <= std::vector<double>{}.max_size()/n, "Invalid network size");
    require(isfinite(cfg_.hr) && cfg_.hr > 0 && isfinite(60/cfg_.hr), "Invalid heart rate");
    require(!cfg_.bounded_leaflet || cfg_.rk4, "Bounded leaflet contact requires RK4");
    if (cfg_.cuff_protocol) cfg_.cuff_protocol->validate();

    std::unordered_map<std::string, std::size_t> index;
    index.reserve(n);
    std::vector<std::size_t> connected;
    connected.reserve(n);
    hill_norm_.reserve(n);
    bool has_cuff = false;
    for (std::size_t i = 0; i < n; ++i) {
        const auto& u = cfg_.nodes[i];
        check_name(u.name);
        require(index.emplace(u.name, i).second, "Duplicate pressure node: ", u.name);
        check_node(u, cfg_);
        hill_norm_.push_back(check_activation(u, cfg_.rk4, 60/cfg_.hr));
        if (u.cuff_wall) has_cuff = true;
        if (u.activation != Activation::junction) connected.push_back(i);
        if (u.s || u.slope || u.activation == Activation::junction) constrained_.push_back(i);
    }
    require(!cfg_.cuff_protocol || has_cuff, "Cuff requires at least one CuffSegment");

    std::vector<std::vector<std::size_t>> adjacent(connected.size() == n ? 0 : n);
    std::unordered_set<std::string> names;
    names.reserve(cfg_.branches.size());
    links_.reserve(cfg_.branches.size());
    std::size_t valves = 0;
    for (const auto& e : cfg_.branches) {
        check_name(e.name);
        require(names.insert(flow_column(e)).second, "Duplicate flow column: ", e.name);
        const auto from = index.find(e.from), to = index.find(e.to);
        if (from == index.end() || to == index.end() || from == to)
            throw std::invalid_argument("Invalid branch endpoints: " + e.from + " -> " + e.to);
        const auto a = from->second, b = to->second;
        check_branch(e, cfg_.nodes[a], cfg_.nodes[b], cfg_.rk4);
        links_.push_back({a, b});
        if (e.kp > 0) n_motion_ += 2;
        if (e.dynamic_valve) ++valves;
        if (cfg_.nodes[a].activation == Activation::junction ||
            cfg_.nodes[b].activation == Activation::junction) {
            adjacent[a].push_back(b);
            adjacent[b].push_back(a);
        }
    }
    check_junctions(adjacent, connected);

    // State::motion is ordered by leaflet, diaphragm and then valve opening.
    std::unordered_set<std::string> kg_names, paired;
    for (const auto& d : cfg_.diaphragms) {
        check_name(d.name);
        require(cfg_.rk4 && kg_names.insert(d.name).second &&
                index.count(d.atrium) && index.count(d.ventricle) &&
                diaphragm_port(cfg_.nodes[index.at(d.atrium)]) &&
                diaphragm_port(cfg_.nodes[index.at(d.ventricle)]) &&
                paired.insert(d.atrium).second && paired.insert(d.ventricle).second,
                "Invalid diaphragm pair or integrator: ", d.name);
        for (double x : {d.mass, d.area, d.ke, d.kf, d.ksta, d.kstv})
            require(isfinite(x) && x >= 0, "Invalid diaphragm coefficient on ", d.name);
        require(d.mass > 0 && d.area > 0, "Require positive diaphragm mass and area");
        kg_links_.push_back({index.at(d.atrium), index.at(d.ventricle)});
        n_motion_ += 2;
    }
    zeta_offset_ = n_motion_;
    n_motion_ += valves;
    // A chamber belongs to one mechanical model. Its vascular connections
    // remain independent of the order in which the four slots are declared.
    cardiac_index_.assign(n, n);
    for (const auto& d : cfg_.hearts) {
        check_name(d.name);
        require(cfg_.rk4 && kg_names.insert(d.name).second &&
                isfinite(d.kpc) && d.kpc >= 0 && isfinite(d.vpc0) && d.vpc0 > 0 &&
                isfinite(d.phi) && d.phi > 0 && isfinite(d.vextra) && d.vextra >= 0,
                "Invalid pericardial parameters, name or integrator: ", d.name);
        for (const auto& name : {d.la, d.ra, d.lv, d.rv}) {
            require(index.count(name) && paired.insert(name).second,
                    "Missing or multiply coupled chamber: ", name);
            const auto i = index.at(name);
            require(cfg_.nodes[i].activation == Activation::mynard &&
                    (cardiac_.size()%4 < 2 || cfg_.nodes[i].mu_av == 0),
                    "Expected mynard chamber with zero ventricular muAV: ", name);
            cardiac_index_[i] = cardiac_.size();
            cardiac_.push_back(i);
        }
    }
    for (std::size_t i=0; i<n; ++i)
        if (cfg_.nodes[i].activation == Activation::mynard)
            require(cardiac_index_[i] < n, "No MynardHeart for ", cfg_.nodes[i].name);
    prepare_coronary();
    std::vector<double> initial_elastance;
    elastance(0, initial_elastance);
}
} // namespace eon::cardio
