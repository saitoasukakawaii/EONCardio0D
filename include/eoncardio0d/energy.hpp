#pragma once

#include <eoncardio0d/core.hpp>

namespace eon::cardio {
struct TimeCourseSummary;

namespace diagnostic {

// Positive work is into the modeled system. Losses are positive magnitudes.
// Storage is passive elastic, hydraulic inertial or diaphragm mechanical energy.
struct StoredEnergy {
    double initial_j = 0, final_j = 0;
};

struct NodeEnergy : StoredEnergy {
    double active_j = 0, external_j = 0, port_j = 0, viscous_loss_j = 0;
};

struct BranchEnergy : StoredEnergy {
    double transfer_j = 0, hydraulic_loss_j = 0;
};

struct DiaphragmEnergy : StoredEnergy {
    double tissue_j = 0, damping_loss_j = 0;
    double fluid_sweep_j = 0, pressure_force_j = 0;
};

struct EnergyBalance : StoredEnergy {
    std::vector<NodeEnergy> nodes;           // same order as Config
    std::vector<BranchEnergy> branches;
    std::vector<DiaphragmEnergy> diaphragms;
    std::size_t substeps = 0, evaluations = 0;
    double duration_s = 0;
    double active_j = 0, external_j = 0, port_j = 0, transfer_j = 0, tissue_j = 0;
    double viscous_loss_j = 0, hydraulic_loss_j = 0, damping_loss_j = 0;
    // The signed sum of both sides of the moving interface. An internal
    // conservative coupling requires cancellation, independently of the ODE solve.
    double interface_j = 0;
    double be_damping_j = 0, be_transfer_correction_j = 0;
    double stored_change_j = 0, integrated_storage_rate_j = 0;
    double input_j = 0, loss_j = 0;
    double balance_error_j = 0;   // change - (input - loss), before any corrections
    double accounted_error_j = 0; // also account for interface and BE discretization
    double max_stage_error_w = 0, max_cumulative_error_j = 0;
};

// Replay every solver stage on the true interval. Periodic results use the
// reported beat even at the cycle limit. A time course includes all steps,
// including unsampled tails. No straight-chord or periodic correction.
// Throws for an unsupported constitutive law or incompatible stored history.
EnergyBalance energy_balance(const Config& cfg, const Result& result);
EnergyBalance energy_balance(const Config& cfg, const TimeCourseSummary& result);

} // namespace diagnostic
} // namespace eon::cardio
