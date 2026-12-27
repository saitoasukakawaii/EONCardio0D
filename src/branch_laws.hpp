#pragma once

#include <eoncardio0d/core.hpp>
#include <algorithm>
#include <cmath>

namespace eon::cardio::detail {

// Solve R*q + K*q*abs(q) = dp. Backward Euler includes L/h in R and
// the old momentum in dp. This form avoids subtracting nearly equal roots.
inline double resistive_flow(double r, double k, double dp) {
    return k == 0 ? dp/r : dp/(0.5*r + std::hypot(0.5*r, std::sqrt(k)*std::sqrt(std::abs(dp))));
}

inline double leaflet_angle(const Branch& e, double theta, bool bounded) {
    return bounded ? std::clamp(theta, e.min_angle, e.stop) : theta;
}

// Pressure partials are independent: a Bed also sees absolute upstream pressure.
struct Flux { double q, da, db; };

// Both the chamber Newton residual and the volume derivative must use the
// same stage-local law. Inertial branches instead carry their own flow state.
inline Flux algebraic_flux(const Config& cfg, const State& y, std::size_t j,
                           std::size_t a, std::size_t b, double theta = 0) {
    const auto& e = cfg.branches[j];
    if (e.prescribed_flow) return {y.q[j], 0, 0};
    const double dp = y.p[a] - y.p[b];
    if (e.cuff_resistor) {
        const auto i = cfg.nodes[a].cuff_wall ? a : b;
        const double ratio = y.v[i]/cfg.nodes[i].vinit;
        const double g = ratio*ratio/e.r;
        return {dp*g, g, -g};
    }
    if (e.bed) {
        // T16. Only the conductance is clipped. Backflow remains possible.
        const auto& bed = *e.bed;
        const double x = y.p[a]-bed.pext-bed.pzf;
        if (x <= 0) return {0,0,0};
        const double c = 1/(bed.r0*(bed.ptm0-bed.pzf));
        return {dp*x*c, (dp+x)*c, -x*c};
    }
    if (e.cq > 0) {
        double coefficient = e.cq;
        if (e.kp > 0) {
            const double x = leaflet_angle(e,theta,cfg.bounded_leaflet);
            const double ratio = (1-std::cos(x))/(1-std::cos(e.reference));
            coefficient = e.cq*ratio*ratio;
        } else if (dp <= 0) return {0,0,0};
        const double g = coefficient/(2*std::sqrt(std::max(std::abs(dp),1e-16)));
        return {coefficient*std::copysign(std::sqrt(std::abs(dp)),dp), g, -g};
    }
    if (e.valve && dp <= 0) return {0,0,0};
    const double q = resistive_flow(e.r, e.k, dp);
    const double g = 1/(e.r + 2*e.k*std::abs(q));
    return {q, g, -g};
}

} // namespace eon::cardio::detail
