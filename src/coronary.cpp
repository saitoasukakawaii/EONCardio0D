#include <eoncardio0d/cardio.hpp>

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace eon::cardio {
namespace {
void validate(const CoronaryLayer& d) {
    if (d.name.empty() || d.from == d.to ||
        !(d.wall == "LV" || d.wall == "RV" || d.wall == "septum") ||
        !(d.depth >= 0 && d.depth <= 1 && d.alpha >= 0 && std::isfinite(d.alpha)) ||
        !std::isfinite(d.ptm1) || !std::isfinite(d.ptm2))
        throw std::invalid_argument("Invalid coronary layer: " + d.name);
    for (double v : {d.c1,d.c2,d.v1,d.v2,d.r1,d.rm,d.r2})
        if (!(v > 0 && std::isfinite(v)))
            throw std::invalid_argument("Nonpositive coronary parameter: " + d.name);
}
} // namespace

void add_coronary_layer(Config& cfg, const CoronaryLayer& d) {
    validate(d);
    Node a, v;
    a.name = d.name+".a";
    v.name = d.name+".v";
    a.ep = 1/d.c1;
    v.ep = 1/d.c2;
    a.vinit = d.v1;
    v.vinit = d.v2;
    a.pext = d.ptm1 - d.v1/d.c1;
    v.pext = d.ptm2 - d.v2/d.c2;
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
    for (const auto& d : cfg_.coronary) {
        validate(d);
        auto heart = std::find_if(cfg_.hearts.begin(),cfg_.hearts.end(),
            [&](const auto& h){ return h.name == d.heart; });
        if (heart == cfg_.hearts.end())
            throw std::invalid_argument("Unknown coronary heart: " + d.heart);
        auto leg = [&](const std::string& suffix, const std::string& from, const std::string& to) {
            for (std::size_t j=0; j<links_.size(); ++j) {
                const auto& e = cfg_.branches[j];
                if (e.name == d.name+suffix && e.from == from && e.to == to && !coronary_leg_[j]
                    && e.l == 0 && e.k == 0 && e.r > 0 && !e.valve) {
                    coronary_leg_[j] = true;
                    return j;
                }
            }
            throw std::invalid_argument("Invalid coronary connection: " + d.name+suffix);
        };
        const auto in = leg(".in",d.from,d.name+".a");
        const auto mid = leg(".mid",d.name+".a",d.name+".v");
        const auto out = leg(".out",d.name+".v",d.to);
        const auto [a,v] = links_[mid];
        internal[a] = internal[v] = true;
        layers_.push_back({static_cast<std::size_t>(heart-cfg_.hearts.begin()),a,v,in,mid,out});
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
}

void Network::coronary_flow(State& y) const {
    for (std::size_t k=0; k<layers_.size(); ++k) {
        const auto& d = cfg_.coronary[k];
        const auto& p = layers_[k];
        const auto lv = cardiac_[4*p.heart+2], rv = cardiac_[4*p.heart+3];
        const auto vent = d.wall == "RV" ? rv : lv;
        const double outer = d.wall == "septum" ? y.p[rv] : y.ppc[p.heart];
        const double stressed = y.v[vent]-cfg_.nodes[vent].v0;
        if (!(stressed > 0 && y.v[p.a] > 0 && y.v[p.v] > 0))
            throw std::runtime_error("Nonpositive effective volume in " + d.name);
        const double cep = (1-d.depth)*outer + d.depth*y.p[vent];
        const double pim = cep + d.alpha*y.p[vent]/stressed;
        // T17 in integrated form. The reference pressure is transmural.
        y.p[p.a] = pim + d.ptm1 + (y.v[p.a]-d.v1)/d.c1;
        y.p[p.v] = pim + d.ptm2 + (y.v[p.v]-d.v2)/d.c2;
        // T18-T19. Use the same branch flows to update both incident volumes.
        const double a = d.v1/y.v[p.a], v = d.v2/y.v[p.v];
        y.q[p.inlet] = (y.p[links_[p.inlet].from]-y.p[p.a])/(d.r1*a*a);
        y.q[p.mid] = (y.p[p.a]-y.p[p.v])/(d.rm*(0.75*a*a + 0.25*v*v));
        y.q[p.outlet] = (y.p[p.v]-y.p[links_[p.outlet].to])/(d.r2*v*v);
    }
}
} // namespace eon::cardio
