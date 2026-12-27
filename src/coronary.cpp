#include <eoncardio0d/core.hpp>

#include "branch_laws.hpp"

#include <cmath>
#include <stdexcept>
#include <string_view>
#include <unordered_map>

namespace eon::cardio {
namespace {
void validate(const CoronaryLayer& d) {
    if (d.drive) {
        const auto& s = *d.drive;
        if (!d.heart.empty() || !d.wall.empty() || s.ventricle.empty() ||
            !std::isfinite(s.source_resistance) || s.source_resistance < 0 ||
            (s.outlet.empty() != (s.source_resistance == 0)))
            throw std::invalid_argument("Invalid ventricular drive at " + d.name);
    } else if (d.heart.empty() || !(d.wall == "LV" || d.wall == "RV" || d.wall == "septum")) {
        throw std::invalid_argument("Invalid coronary heart or wall: " + d.name);
    }
    if (d.name.empty() || d.from == d.to ||
        !(d.depth >= 0 && d.depth <= 1 && d.alpha >= 0 && std::isfinite(d.alpha)) ||
        !std::isfinite(d.ptm1) || !std::isfinite(d.ptm2))
        throw std::invalid_argument("Invalid coronary layer: " + d.name);
    for (double v : {d.c1,d.c2,d.v1,d.v2,d.r1,d.rm,d.r2})
        if (!(v > 0 && std::isfinite(v)))
            throw std::invalid_argument("Nonpositive coronary parameter: " + d.name);
}
Node storage(const std::string& name, double c, double volume, double ptm) {
    Node u;
    u.name = name;
    u.ep = 1/c;
    u.vinit = volume;
    u.pext = ptm - volume/c;
    return u;
}

// The layer owns both pressure laws. An edit to a generated node alone would
// otherwise disappear when coronary_flow() overwrites its pressure.
void check_storage(const Node& u, const Node& expected) {
    if (u.activation != Activation::passive || u.cuff_wall || u.beta != 0 ||
        u.s != 0 || u.slope != 0 || u.v0 != 0 || u.ep != expected.ep ||
        u.vinit != expected.vinit || u.pext != expected.pext)
        throw std::invalid_argument("Inconsistent coronary storage: " + u.name);
}
} // namespace

void add_coronary_layer(Config& cfg, const CoronaryLayer& d) {
    validate(d);
    const Node a = storage(d.name+".a", d.c1, d.v1, d.ptm1);
    const Node v = storage(d.name+".v", d.c2, d.v2, d.ptm2);
    cfg.nodes.push_back(a);
    cfg.nodes.push_back(v);
    cfg.branches.push_back({d.name+".in", d.from, a.name, d.r1});
    cfg.branches.push_back({d.name+".mid", a.name, v.name, d.rm});
    cfg.branches.push_back({d.name+".out", v.name, d.to, d.r2});
    cfg.coronary.push_back(d);
}

void Network::prepare_coronary() {
    if (cfg_.coronary.empty()) return;
    if (!cfg_.rk4) throw std::invalid_argument("CoronaryLayer requires rk4");
    coronary_leg_.resize(links_.size());
    std::vector<bool> internal(cfg_.nodes.size());
    // Model construction has already validated unique names and all endpoints.
    std::unordered_map<std::string_view, std::size_t> edges, hearts, nodes;
    for (std::size_t j=0; j<cfg_.nodes.size(); ++j) nodes.emplace(cfg_.nodes[j].name, j);
    for (std::size_t j=0; j<links_.size(); ++j) edges.emplace(cfg_.branches[j].name, j);
    for (std::size_t j=0; j<cfg_.hearts.size(); ++j) hearts.emplace(cfg_.hearts[j].name, j);
    for (const auto& d : cfg_.coronary) {
        validate(d);
        auto heart = cfg_.hearts.size(), vent = cfg_.nodes.size(), ejection = links_.size();
        if (d.drive) {
            const auto& s = *d.drive;
            const auto node = nodes.find(s.ventricle);
            if (node == nodes.end())
                throw std::invalid_argument("Unknown coronary ventricle: " + s.ventricle);
            vent = node->second;
            const auto kind = cfg_.nodes[vent].activation;
            if (kind != Activation::ventricle && kind != Activation::cosine &&
                kind != Activation::two_hill)
                throw std::invalid_argument("Expected a time-varying elastance at " + s.ventricle);
            if (!s.outlet.empty()) {
                const auto found = edges.find(s.outlet);
                if (found == edges.end())
                    throw std::invalid_argument("Unknown ventricular outlet: " + s.outlet);
                ejection = found->second;
                const auto& b = cfg_.branches[ejection];
                const auto target = cfg_.nodes[links_[ejection].to].activation;
                if (links_[ejection].from != vent || !b.valve || b.r < s.source_resistance ||
                    (target != Activation::passive && target != Activation::pressure))
                    throw std::invalid_argument("Invalid ventricular outlet: " + s.outlet);
            }
        } else {
            const auto found = hearts.find(d.heart);
            if (found == hearts.end())
                throw std::invalid_argument("Unknown coronary heart: " + d.heart);
            heart = found->second;
        }
        auto leg = [&](const std::string& suffix, const std::string& from,
                       const std::string& to, double resistance) {
            const auto found = edges.find(d.name+suffix);
            if (found != edges.end()) {
                const auto j = found->second;
                const auto& e = cfg_.branches[j];
                if (e.from == from && e.to == to && !coronary_leg_[j] &&
                    e.l == 0 && e.k == 0 && e.r == resistance && !e.valve && !e.cuff_resistor) {
                    coronary_leg_[j] = true;
                    return j;
                }
            }
            throw std::invalid_argument("Invalid coronary connection: " + d.name+suffix);
        };
        const auto in = leg(".in",d.from,d.name+".a",d.r1);
        const auto mid = leg(".mid",d.name+".a",d.name+".v",d.rm);
        const auto out = leg(".out",d.name+".v",d.to,d.r2);
        const auto [a,v] = links_[mid];
        check_storage(cfg_.nodes[a], storage(d.name+".a", d.c1, d.v1, d.ptm1));
        check_storage(cfg_.nodes[v], storage(d.name+".v", d.c2, d.v2, d.ptm2));
        internal[a] = internal[v] = true;
        layers_.push_back({heart,a,v,in,mid,out,vent,ejection});
    }
    // Neither a hidden third port nor a direct feedback into the ventricular
    // pressure equations is part of this two-port reduction.
    for (const auto& p : layers_) {
        for (auto i : {links_[p.inlet].from, links_[p.outlet].to}) {
            const auto type = cfg_.nodes[i].activation;
            if (internal[i] || (type != Activation::passive && type != Activation::pressure))
                throw std::invalid_argument("Connect a coronary bed to vascular or pressure nodes");
        }
    }
    for (std::size_t j=0; j<links_.size(); ++j)
        if (!coronary_leg_[j] && (internal[links_[j].from] || internal[links_[j].to]))
            throw std::invalid_argument("Coronary internal nodes cannot have additional ports");
    for (const auto& pair : kg_links_)
        if (internal[pair.from] || internal[pair.to])
            throw std::invalid_argument("Coronary internal nodes cannot move a diaphragm");
}

void Network::coronary_flow(State& y, const std::vector<double>& elastance) const {
    for (std::size_t k=0; k<layers_.size(); ++k) {
        const auto& d = cfg_.coronary[k];
        const auto& p = layers_[k];
        if (!(y.v[p.a] > 0 && y.v[p.v] > 0))
            throw std::runtime_error("Nonpositive effective volume in " + d.name);
        double pim;
        if (d.drive) {
            // Drost & Drost (B4), zero epicardial pressure. Table I of
            // Avanzolini distinguishes the internal pump and cavity pressure.
            // Read the current stage even if the valve follows this layer.
            double cavity = y.p[p.ventricle];
            if (p.ejection < links_.size()) {
                const auto j = p.ejection;
                const double q = cfg_.branches[j].l > 0 ? y.q[j] :
                    detail::algebraic_flux(cfg_, y, j, p.ventricle, links_[j].to).q;
                cavity -= d.drive->source_resistance*q;
            }
            pim = d.depth*cavity + d.alpha*elastance[p.ventricle];
        } else {
            const auto lv = cardiac_[4*p.heart+2], rv = cardiac_[4*p.heart+3];
            const auto vent = d.wall == "RV" ? rv : lv;
            const double outer = d.wall == "septum" ? y.p[rv] : y.ppc[p.heart];
            const double stressed = y.v[vent]-cfg_.nodes[vent].v0;
            if (!(stressed > 0))
                throw std::runtime_error("Nonpositive effective volume in " + d.name);
            const double cep = (1-d.depth)*outer + d.depth*y.p[vent];
            pim = cep + d.alpha*y.p[vent]/stressed;
        }
        // T17 in integrated form. The reference pressure is transmural.
        y.p[p.a] = pim + d.ptm1 + (y.v[p.a]-d.v1)/d.c1;
        y.p[p.v] = pim + d.ptm2 + (y.v[p.v]-d.v2)/d.c2;
        // T18-T19. Use the same branch flows to update both incident volumes.
        const double a = d.fixed_resistance ? 1. : d.v1/y.v[p.a];
        const double v = d.fixed_resistance ? 1. : d.v2/y.v[p.v];
        y.q[p.inlet] = (y.p[links_[p.inlet].from]-y.p[p.a])/(d.r1*a*a);
        y.q[p.mid] = (y.p[p.a]-y.p[p.v])/(d.rm*(0.75*a*a + 0.25*v*v));
        y.q[p.outlet] = (y.p[p.v]-y.p[links_[p.outlet].to])/(d.r2*v*v);
    }
}
} // namespace eon::cardio
