#pragma once
#include <eoncardio0d/core.hpp>
#include <functional>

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
// Absolute injection, flow and transfer waves, over the full interval
// including unsampled tails. Positive and negative requests are magnitudes.
// Transfer is oriented along a branch, not necessarily into the network.
struct PrescribedVolume {
    std::size_t boundary; // index in Config::boundaries
    double positive_ml, negative_ml, requested_ml, applied_ml;
};
struct TransientResult {
    State initial;
    std::vector<TransientSample> samples;
    double volume_initial_ml = 0;
    double volume_max_residual_ml = 0;
    std::vector<PrescribedVolume> prescribed;
};

TransientResult simulate_transient(Config cfg, const std::vector<TransientSegment>& segments);

struct TransientSummary {
    State initial;
    TransientSample last{};
    std::size_t sample_count = 0;
    double volume_initial_ml = 0;
    double volume_max_residual_ml = 0;
    std::vector<PrescribedVolume> prescribed;
};

// Called synchronously after each accepted step and its volume balance.
// The sample is borrowed only for the callback. Copy anything needed later.
// Exceptions propagate immediately. The observer may have seen a valid prefix.
using TransientObserver = std::function<void(const TransientSample&)>;
TransientSummary stream_transient(Config cfg, const std::vector<TransientSegment>& segments,
                                  const TransientObserver& observe);

struct TimeCourseSummary {
    TransientSummary integration; // all steps, including those after the last selected sample
    std::size_t output_samples = 0;
    double last_sample_s = 0;
};

// Use the configuration's fixed-duration protocol. q and p are endpoint
// values. qmean and qforward cover the interval since the previous output
// (or time zero for the first). The callback borrows, and must not mutate.
TimeCourseSummary stream_time_course(Config cfg, const TransientObserver& observe);

} // namespace eon::cardio
