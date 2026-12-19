#pragma once
#include <eoncardio0d/core.hpp>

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

TransientResult simulate_transient(Config cfg, const std::vector<TransientSegment>& segments);

} // namespace eon::cardio
