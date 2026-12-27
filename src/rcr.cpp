#include <eoncardio0d/rcr.hpp>

#include <cmath>
#include <stdexcept>

namespace eon::cardio {
namespace {

// Pfaller et al. (2021), doi:10.1007/s10439-021-02796-x, Eq. 14.
// For each linear interval integrate tau*x' + x = u(t) exactly. The
// coefficient of the right endpoint is 1 - (1 - exp(-z))/z, z = dt/tau.
// Use a series near zero to keep the fixed point accurate for slow loads.
double advance(double x, double left, double right, double z) {
    const double decay = std::exp(-z), loss = -std::expm1(-z);
    if (z < 1e-3) {
        const double w = z*(.5 - z*(1./6 - z*(1./24 - z*(1./120 - z/720))));
        return decay*x + (loss-w)*left + w*right;
    }
    const double mean = loss/z;
    return decay*x + (mean-decay)*left + (1-mean)*right;
}

struct Input {
    double first, mean, filtered;
};

Input input(const Config& cfg, const Node& node, BoundaryKind kind, double fallback,
            double period, double tau) {
    for (const auto& wave : cfg.boundaries) {
        if (wave.name != node.name || wave.kind != kind) continue;
        double x = 0, mean = 0;
        for (std::size_t i = 1; i < wave.samples.size(); ++i) {
            const auto& a = wave.samples[i-1];
            const auto& b = wave.samples[i];
            const double dt = b.time_s-a.time_s;
            x = advance(x, a.value, b.value, dt/tau);
            mean += (dt/period)*(.5*a.value + .5*b.value);
        }
        return {wave.samples.front().value, mean, x/(-std::expm1(-period/tau))};
    }
    return {fallback, fallback, fallback};
}

bool joins(const Branch& b, const Node& n, const Node& m) {
    return (b.from == n.name && b.to == m.name) || (b.from == m.name && b.to == n.name);
}

} // namespace

std::optional<RcrReference> periodic_rcr(const Network& network) {
    const auto& cfg = network.config();
    for (const auto& wave : cfg.boundaries)
        if (wave.clock == BoundaryClock::absolute) return std::nullopt;
    const auto& nodes = cfg.nodes;
    if (nodes.size() != 3 || cfg.branches.size() != 2 ||
        !cfg.diaphragms.empty() || cfg.cuff_protocol) return std::nullopt;
    std::size_t inlet = 3, storage = 3, outlet = 3;
    for (std::size_t i = 0; i < nodes.size(); ++i) {
        if (nodes[i].activation == Activation::junction) inlet = i;
        if (nodes[i].activation == Activation::pressure) outlet = i;
        if (nodes[i].activation == Activation::passive) storage = i;
    }
    if (inlet == 3 || storage == 3 || outlet == 3) return std::nullopt;
    const auto& c = nodes[storage];
    if (c.s || c.slope || c.beta || c.cuff_wall) return std::nullopt;
    double rp = 0, rd = 0;
    for (const auto& b : cfg.branches) {
        if (b.r <= 0 || b.l || b.k || b.valve || b.bed || b.cuff_resistor) return std::nullopt;
        if (joins(b, nodes[inlet], c)) rp = b.r;
        if (joins(b, nodes[outlet], c)) rd = b.r;
    }
    if (!rp || !rd) return std::nullopt;
    const double period = 60./cfg.hr, tau = rd/c.ep;
    if (!(tau > 0 && std::isfinite(tau) && period/tau > 0))
        throw std::domain_error("Unrepresentable RCR time constant");

    // Solve in transmural pressure. For any four piecewise linear grids,
    // tau*x' + x = Pd - Pext - wall + Rd*(Q + injection).
    // Only the inlet flow crosses Rp. Wall pressure returns algebraically
    // when reconstructing the intraluminal pressure at zero phase.
    const auto q = input(cfg, nodes[inlet], BoundaryKind::flow, nodes[inlet].qsource, period, tau);
    const auto p = input(cfg, nodes[outlet], BoundaryKind::pressure, nodes[outlet].pext, period, tau);
    const auto wall = input(cfg, c, BoundaryKind::reference, 0, period, tau);
    const auto source = input(cfg, c, BoundaryKind::injection, 0, period, tau);
    const double filtered = p.filtered + rd*(q.filtered+source.filtered) - wall.filtered;
    const double pc = filtered + wall.first;
    const double volume = c.v0 + (filtered-c.pext)/c.ep;
    const double pin = pc + rp*q.first;
    const double mean = p.mean + (rp+rd)*q.mean + rd*source.mean;
    const double ratio = std::exp(-period/tau)/(-std::expm1(-period/tau));
    const double offset = (c.pext + c.ep*(c.vinit-c.v0))-filtered;
    for (double x : {pc, volume, pin, mean, ratio, offset})
        if (!std::isfinite(x)) throw std::domain_error("RCR reference overflow");
    return RcrReference{inlet, storage, tau, period, pc, volume, pin, mean, ratio, offset};
}

RcrCycleError RcrReference::cycle_error(int cycle) const {
    if (cycle < 2) throw std::invalid_argument("RCR mean change requires two or more cycles");
    // The difference between two solutions with identical forcing solves
    // tau*d' = -d. Integrate d(t) on each beat. See Pfaller et al., Eqs.
    // 19, 22 and 23. No assumption on the sign of the initial discrepancy.
    const double z = period_s/tau_s;
    const double decay = std::exp(-z), loss = -std::expm1(-z);
    const double start_previous = cycle == 2 ? initial_storage_offset_mmhg :
        initial_storage_offset_mmhg*std::exp(-(cycle-2)*z);
    const double start = start_previous*decay;
    return {start*decay, -start*(loss/z), -start_previous*(loss/z)*loss};
}

void initialize_periodic_rcr(Config& cfg) {
    const auto ref = periodic_rcr(Network(cfg));
    if (!ref) throw std::invalid_argument("Periodic initialization requires one linear flow-driven RCR");
    if (ref->storage_volume_at_zero_ml < 0)
        throw std::domain_error("Negative periodic RCR initial volume");
    cfg.nodes[ref->storage].vinit = ref->storage_volume_at_zero_ml;
}

} // namespace eon::cardio
