#pragma once

#include <eoncardio0d/core.hpp>

namespace eon::cardio {

// Signed pressure differences from the continuous initial-value problem.
// The two mean differences use the same units even for zero steady mean.
struct RcrCycleError {
    double endpoint_transient_mmhg; // P(nT) - P*(0)
    double mean_gap_mmhg;           // mean(P*) - mean(P_n)
    double mean_change_mmhg;        // mean(P_n) - mean(P_{n-1})
};

// Continuous periodic solution of a single linear RCR with prescribed
// inlet flow and distal pressure. A wall reference and a direct injection
// may also drive storage. Pressures are intraluminal, in mmHg. Times in s.
struct RcrReference {
    std::size_t inlet, storage;
    double tau_s, period_s;
    double storage_pressure_at_zero_mmhg, storage_volume_at_zero_ml;
    double inlet_pressure_at_zero_mmhg, inlet_mean_mmhg;
    double asymptotic_to_cyclic_ratio; // continuous beat means, same denominator
    double initial_storage_offset_mmhg;
    RcrCycleError cycle_error(int cycle) const; // 1-based, requires at least two beats
};

// Returns nullopt for other topologies. The Network owns validated,
// phase-normalized samples. No time stepping or fitted data are used.
std::optional<RcrReference> periodic_rcr(const Network& network);

// Opt-in change of Vinit only. Rejects unsupported models or an inadmissible
// periodic volume without modifying the supplied configuration.
void initialize_periodic_rcr(Config& cfg);

} // namespace eon::cardio
