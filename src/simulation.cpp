#include <eoncardio0d/transient.hpp>

#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace eon::cardio {
namespace {

double volume(const State& y) {
    const double total = std::accumulate(y.v.begin(), y.v.end(), 0.0);
    if (!std::isfinite(total)) throw std::runtime_error("Nonfinite blood volume");
    return total;
}

// Compare phase-matched waveforms. Each channel has its own scale.
struct BeatError {
    std::vector<double> diff, scale;

    bool l2;
    BeatError(std::size_t count, bool relative_l2)
        : diff(count), scale(count, relative_l2 ? 0.0 : 1.0), l2(relative_l2) {}

    void update(const State& y, const State& old) {
        std::size_t i = 0;
        for (auto member : {&State::p, &State::v, &State::q, &State::motion}) {
            const auto& a = y.*member;
            const auto& b = old.*member;
            for (std::size_t j = 0; j < a.size(); ++j, ++i) {
                if (l2) {
                    diff[i] = std::hypot(diff[i], a[j] - b[j]);
                    scale[i] = std::hypot(scale[i], a[j]);
                } else {
                    diff[i] = std::max(diff[i], std::abs(a[j] - b[j]));
                    scale[i] = std::max(scale[i], std::abs(a[j]));
                }
            }
        }
    }

    double maximum(std::size_t& worst) const {
        double error = 0;
        for (std::size_t i = 0; i < diff.size(); ++i) {
            const double ratio = diff[i] / std::max(scale[i], 1e-12);
            if (!std::isfinite(ratio)) throw std::runtime_error("Nonfinite cycle error");
            if (ratio > error) {
                worst = i;
                error = ratio;
            }
        }
        return error;
    }
};

} // namespace

namespace detail {

// The protocol owns its network copy. Only two scalar boundary values can
// change. Topology, state layout and Hill normalizations stay valid throughout.
class Boundaries {
public:
    explicit Boundaries(Config cfg) : net_(std::move(cfg)) {
        const auto& nodes = net_.config().nodes;
        for (std::size_t i = 0; i < nodes.size(); ++i) {
            const auto& node = nodes[i];
            if (node.activation == Activation::pressure || node.activation == Activation::junction)
                ports_.emplace(node.name, i);
            supplied_ += node.qsource;
        }
        // Orient each crossing into storage. Reservoir-to-reservoir and
        // internal links transfer no blood across the system boundary.
        for (std::size_t j = 0; j < net_.links_.size(); ++j) {
            const auto [a, b] = net_.links_[j];
            const bool from = nodes[a].activation == Activation::pressure;
            const bool to = nodes[b].activation == Activation::pressure;
            if (from != to) crossings_.emplace_back(j, from ? 1.0 : -1.0);
        }
    }

    const Network& network() const { return net_; }

    void apply(const std::vector<BoundaryOverride>& overrides) {
        if (overrides.empty()) return;
        std::unordered_set<std::size_t> changed;
        for (const auto& entry : overrides) {
            const auto port = ports_.find(entry.node);
            if (port == ports_.end() || !std::isfinite(entry.value) ||
                !changed.insert(port->second).second)
                throw std::invalid_argument("Invalid or duplicate boundary override: " + entry.node);
            auto& node = net_.cfg_.nodes[port->second];
            if (node.activation == Activation::pressure) node.pext = entry.value;
            else node.qsource = entry.value;
        }
        supplied_ = 0;
        for (const auto& node : net_.config().nodes) supplied_ += node.qsource;
    }

    // Preserve the two historical summation orders. Fixed-step runs add
    // each crossing's volume directly. Transients sum rates before scaling.
    double accumulate(const State& y, double weight = 1, double total = 0) const {
        const auto& flows = y.qmean.empty() ? y.q : y.qmean;
        total += weight * supplied_;
        for (const auto& [j, sign] : crossings_) total += weight * sign * flows[j];
        if (!std::isfinite(total)) throw std::runtime_error("Nonfinite boundary exchange");
        return total;
    }

private:
    Network net_;
    std::unordered_map<std::string, std::size_t> ports_;
    std::vector<std::pair<std::size_t, double>> crossings_;
    double supplied_ = 0;
};

} // namespace detail

Result simulate(const Config& cfg) {
    if (cfg.cuff_protocol)
        throw std::invalid_argument("Cuff requires absolute time. Use simulate_transient or Network::step.");
    if (cfg.steps_per_cycle < 2 || cfg.min_cycles < 2 || cfg.max_cycles < cfg.min_cycles || !(cfg.tol > 0 && cfg.tol < 1))
        throw std::invalid_argument("Require at least two steps, 2 <= min_cycles <= max_cycles and 0 < tol < 1");

    if (cfg.stable_cycles < 1 || cfg.stable_cycles >= cfg.max_cycles)
        throw std::invalid_argument("Require 1 <= stable_cycles < max_cycles");
    const detail::Boundaries boundaries(cfg);
    const Network& net = boundaries.network();
    detail::Stepper stepper;
    const State initial = net.initial();
    Result result;
    result.dt = (60.0 / cfg.hr) / cfg.steps_per_cycle;
    result.volume_initial = volume(initial);
    result.beat.resize(static_cast<std::size_t>(cfg.steps_per_cycle));

    // Compare each phase before swapping out its sample. After the first
    // beat the displaced vectors become output buffers for the next step.
    auto& next = stepper.next;
    for (int cycle = 0; cycle < cfg.max_cycles; ++cycle) {
        BeatError error(2 * cfg.nodes.size() + cfg.branches.size() + initial.motion.size(), cfg.relative_l2);
        const State* previous = cycle == 0 ? &initial : &result.beat.back();
        for (std::size_t i = 0; i < result.beat.size(); ++i) {
            stepper.step(net, static_cast<double>(i + 1) * result.dt, result.dt, *previous);
            if (cycle != 0) error.update(next, result.beat[i]);
            result.boundary_net_ml = boundaries.accumulate(next, result.dt, result.boundary_net_ml);
            const double drift = std::abs(volume(next) - result.volume_initial - result.boundary_net_ml);
            if (!std::isfinite(drift)) throw std::runtime_error("Nonfinite volume drift");
            result.volume_max_drift = std::max(result.volume_max_drift, drift);
            std::swap(result.beat[i], next);
            previous = &result.beat[i];
        }
        result.cycles = cycle + 1;
        if (cycle == 0) continue;
        result.beat_error = error.maximum(result.worst_channel);
        // min_cycles limits when to stop, not when to start comparing.
        result.stable_cycles = result.beat_error < cfg.tol ? result.stable_cycles + 1 : 0;
        if (result.cycles >= cfg.min_cycles && result.stable_cycles >= cfg.stable_cycles) {
            result.converged = true;
            break;
        }
    }
    return result;
}

TransientResult simulate_transient(Config cfg, const std::vector<TransientSegment>& segments) {
    if (segments.empty()) throw std::invalid_argument("Empty transient protocol");
    TransientResult result;
    std::size_t count = 0;
    for (const auto& seg : segments) {
        if (!(std::isfinite(seg.duration_s) && seg.duration_s > 0 && seg.steps > 0) ||
            seg.steps > result.samples.max_size() - count)
            throw std::invalid_argument("Invalid transient duration or step count");
        count += seg.steps;
    }
    detail::Boundaries boundaries(std::move(cfg));
    const Network& net = boundaries.network();
    detail::Stepper stepper;
    double time = 0, external = 0;
    for (const auto& seg : segments) {
        boundaries.apply(seg.boundary);
        if (result.samples.empty()) {
            result.initial = net.initial();
            result.volume_initial_ml = volume(result.initial);
            result.samples.reserve(count);
        }
        const double start = time;
        const double end = start + seg.duration_s;
        if (!std::isfinite(end) || end <= start) throw std::invalid_argument("Unrepresentable transient time");
        for (std::size_t i = 0; i < seg.steps; ++i) {
            const double next = (i == seg.steps - 1) ? end :
                start + seg.duration_s * (static_cast<double>(i + 1) / static_cast<double>(seg.steps));
            const double h = next - time;
            if (!(h > 0)) throw std::invalid_argument("Unrepresentable transient step");
            const State& previous = result.samples.empty() ? result.initial : result.samples.back().state;
            stepper.step(net, next, h, previous);
            auto& state = stepper.next;
            external += h * boundaries.accumulate(state);
            const double residual = volume(state) - result.volume_initial_ml - external;
            if (!std::isfinite(residual)) throw std::runtime_error("Nonfinite transient inventory");
            result.volume_max_residual_ml = std::max(result.volume_max_residual_ml, std::abs(residual));
            result.samples.push_back({next, std::move(state), external, residual});
            time = next;
        }
    }
    return result;
}

} // namespace eon::cardio
