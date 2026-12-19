#pragma once

#include <eoncardio0d/core.hpp>

namespace eon::cardio::detail {

using Vector = std::vector<double>;

void linear_solve(Vector& jac, Vector& rhs, Vector& scale);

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
    Vector out, denom;
    State slopes[4];
    Vector base, plus, minus, origin;
    // The chamber solve can run inside every pressure residual evaluation.
    struct {
        PressureSystem pressure;
        Vector out, deriv, base, correction;
    } heart;

    void step(const Network& net, double t, double h, const State& old) {
        net.check_step(t, h, old);
        if (net.config().rk4) net.rk_step(t, h, old, *this);
        else net.solve(t, h, old, false, *this);
    }
};

} // namespace eon::cardio::detail
