#include <eoncardio0d/cardio.hpp>

#include <algorithm>
#include <cmath>
#include <numeric>
#include <stdexcept>
#include <unordered_set>
#include <utility>

namespace eon::cardio {
namespace {

double volume(const State& y) {
    return std::accumulate(y.v.begin(), y.v.end(), 0.0);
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

Result simulate(const Config& cfg) {
    if (cfg.cuff_protocol)
        throw std::invalid_argument("Cuff requires absolute time. Use simulate_transient or Network::step.");
    if (cfg.steps_per_cycle < 2 || cfg.min_cycles < 2 || cfg.max_cycles < cfg.min_cycles || !(cfg.tol > 0 && cfg.tol < 1))
        throw std::invalid_argument("Require at least two steps, 2 <= min_cycles <= max_cycles and 0 < tol < 1");

    if (cfg.stable_cycles < 1 || cfg.stable_cycles >= cfg.max_cycles)
        throw std::invalid_argument("Require 1 <= stable_cycles < max_cycles");
    const Network net(cfg);
    const State initial = net.initial();
    Result result;
    result.dt = (60.0 / cfg.hr) / cfg.steps_per_cycle;
    result.volume_initial = volume(initial);
    result.beat.resize(static_cast<std::size_t>(cfg.steps_per_cycle));

    // Orient each crossing into the simulated volume. Internal and reservoir-to-
    // reservoir flows do not change the inventory. Closed loops have no crossings.
    double supplied = 0;
    for (const auto& node : cfg.nodes) supplied += node.qsource;
    std::unordered_set<std::string> boundary;
    for (const auto& node : cfg.nodes)
        if (node.activation == Activation::pressure) boundary.insert(node.name);
    std::vector<std::pair<std::size_t, double>> crossings;
    for (std::size_t j = 0; j < cfg.branches.size(); ++j) {
        const auto& branch = cfg.branches[j];
        const bool from = boundary.count(branch.from), to = boundary.count(branch.to);
        if (from != to) crossings.emplace_back(j, from ? 1.0 : -1.0);
    }

    // Reuse the previous beat in place. Compare each phase before replacing it.
    for (int cycle = 0; cycle < cfg.max_cycles; ++cycle) {
        BeatError error(2 * cfg.nodes.size() + cfg.branches.size() + initial.motion.size(), cfg.relative_l2);
        const State* previous = cycle == 0 ? &initial : &result.beat.back();
        for (std::size_t i = 0; i < result.beat.size(); ++i) {
            State next = net.step(static_cast<double>(i + 1) * result.dt, result.dt, *previous);
            if (cycle != 0) error.update(next, result.beat[i]);
            const auto& flows = next.qmean.empty() ? next.q : next.qmean;
            result.boundary_net_ml += result.dt * supplied;
            for (const auto& [j, sign] : crossings)
                result.boundary_net_ml += result.dt * sign * flows[j];
            const double drift = std::abs(volume(next) - result.volume_initial - result.boundary_net_ml);
            result.volume_max_drift = std::max(result.volume_max_drift, drift);
            result.beat[i] = std::move(next);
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

} // namespace eon::cardio
