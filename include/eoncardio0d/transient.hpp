#pragma once
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <numeric>
#include <stdexcept>
#include <utility>

namespace eon::cardio {

// Piecewise-constant external boundary interventions, not a periodic solver.
// At a segment boundary, only prescribed pressure or junction injection may
// change. Changes persist. Dynamic state is never restarted or reinitialized.
struct BoundaryOverride {
    std::string node;
    double value; // mmHg at prescribed pressure, mL/s at junction
};
struct TransientSegment {
    double duration_s;
    std::size_t steps;
    std::vector<BoundaryOverride> boundary;
};
struct TransientSample {
    double time_s;
    State state;
    double external_net_ml;
    double volume_residual_ml;
};
struct TransientResult {
    State initial;
    std::vector<TransientSample> samples;
    double volume_initial_ml = 0;
    double volume_max_residual_ml = 0;
};

inline TransientResult simulate_transient(Config cfg,
        const std::vector<TransientSegment>& segments) {
    if (segments.empty()) throw std::invalid_argument("Empty transient protocol");
    TransientResult result;
    State previous;
    double time = 0, external = 0;
    bool first = true;
    auto inventory = [](const State& s) {
        return std::accumulate(s.v.begin(), s.v.end(), 0.0);
    };
    auto boundary_node = [&](const std::string& name) {
        auto it = std::find_if(cfg.nodes.begin(), cfg.nodes.end(),
            [&](const Node& n) { return n.name == name; });
        if (it == cfg.nodes.end()) throw std::invalid_argument("Unknown boundary node: " + name);
        return it;
    };
    std::vector<double> signs;
    for (const auto& b : cfg.branches) {
        const bool a = boundary_node(b.from)->activation == Activation::pressure;
        const bool z = boundary_node(b.to)->activation == Activation::pressure;
        signs.push_back(static_cast<double>(a) - static_cast<double>(z));
    }
    for (const auto& seg : segments) {
        if (!(std::isfinite(seg.duration_s) && seg.duration_s > 0 && seg.steps > 0))
            throw std::invalid_argument("Invalid transient duration or step count");
        std::vector<std::string> changed;
        for (const auto& override_ : seg.boundary) {
            if (!std::isfinite(override_.value) ||
                std::find(changed.begin(), changed.end(), override_.node) != changed.end())
                throw std::invalid_argument("Invalid or duplicate boundary override");
            changed.push_back(override_.node);
            auto n = boundary_node(override_.node);
            if (n->activation == Activation::pressure) n->pext = override_.value;
            else if (n->activation == Activation::junction) n->qsource = override_.value;
            else throw std::invalid_argument("Override requires pressure or junction: " + n->name);
        }
        const Network net(cfg);
        if (first) {
            previous = net.initial();
            result.initial = previous;
            result.volume_initial_ml = inventory(previous);
            first = false;
        }
        const double start = time;
        const double end = start + seg.duration_s;
        if (!std::isfinite(end) || end <= start) throw std::invalid_argument("Unrepresentable transient time");
        double supplied = 0;
        for (const auto& n : cfg.nodes) supplied += n.qsource;
        for (std::size_t i = 0; i < seg.steps; ++i) {
            const double next = (i == seg.steps - 1) ? end :
                start + seg.duration_s * (static_cast<double>(i + 1) / static_cast<double>(seg.steps));
            const double h = next - time;
            if (!(h > 0)) throw std::invalid_argument("Unrepresentable transient step");
            State state = net.step(next, h, previous);
            const auto& flux = state.qmean.empty() ? state.q : state.qmean;
            if (flux.size() != signs.size()) throw std::runtime_error("Transient flux size mismatch");
            double net_supply = supplied;
            for (std::size_t j = 0; j < signs.size(); ++j) net_supply += signs[j] * flux[j];
            external += h * net_supply;
            const double residual = inventory(state) - result.volume_initial_ml - external;
            if (!std::isfinite(residual)) throw std::runtime_error("Nonfinite transient inventory");
            result.volume_max_residual_ml = std::max(result.volume_max_residual_ml, std::abs(residual));
            result.samples.push_back({next, state, external, residual});
            previous = std::move(state);
            time = next;
        }
    }
    return result;
}

} // namespace eon::cardio
