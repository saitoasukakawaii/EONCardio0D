#pragma once

#include <eoncardio0d/core.hpp>

#include <functional>

namespace eon::cardio::detail {

using Vector = std::vector<double>;

void linear_solve(Vector& jac, Vector& rhs, Vector& scale);
double interpolate(const PeriodicBoundary& wave, double time, double lag = 0);

struct PressureSystem {
    Vector jac, rhs, scale;

    void resize(std::size_t n) {
        jac.resize(n*n);
        rhs.resize(n);
        scale.resize(n);
    }
};

// One workspace per integration, never shared via a Network. A stage completely
// overwrites its derivatives. No history or warm start lives in these buffers.
struct Stepper {
    State next;  // write here, then swap with the previous beat's consumed sample
    Vector elastance;
    PressureSystem pressure;  // BE or RK4 junction / viscous solve
    Vector conductance, shunt; // BE forest, one entry per edge and node
    Vector out, denom;
    // Values are sampled once per stage, outside pressure Newton iterations.
    Vector exterior, supply, mean_supply; // BE mean for absolute injections
    // End of this internal step on the periodic drive clock. Keep the
    // actual time for callbacks and one-shot protocols. Both start at zero.
    double cycle_end = 0;
    // A sample is absolute_end - (remaining + stage_lag). Keep small
    // offsets separate so a narrow ramp still has a midpoint late in a run.
    double absolute_end = 0, remaining = 0;
    double source_rate = 0, source_mean = 0;
    void sample_boundaries(const Network& net, double t, double stage_lag, State& stage);
    State slopes[4];
    Vector base, plus, minus, origin;
    // The chamber solve can run inside every pressure residual evaluation.
    struct {
        PressureSystem pressure;
        Vector out, deriv, base, correction;
    } heart;

    State intermediate;
    Vector mean, forward;
    // Optional, run-local observers. Newton trials and the extra endpoint
    // reconstruction in RK4 are not quadrature samples.
    using Observer = std::function<void(const State&, const State&, double)>;
    Observer rk_sample; // stage, rates, weight in seconds
    Observer accepted;  // previous, accepted, substep in seconds
    void step(const Network& net, double t, double h, const State& old);
};

} // namespace eon::cardio::detail
