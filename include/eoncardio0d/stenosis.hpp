#pragma once

#include <cmath>
#include <initializer_list>
#include <stdexcept>

namespace eon::cardio {

// Circular stenosis. Diameter reduction is a fraction, e.g. .75 means
// Ds = .25 D0 and As = .0625 A0. Zero denotes a separate bypass topology.
struct Stenosis {
    double length_m, diameter_m, diameter_reduction;
    double density_kg_m3, viscosity_pa_s;
};

struct StenosisParameters {
    double resistance, inertance, quadratic_loss; // mmHg, mL, s, in Branch order
};

// Drost & Drost (2025), doi:10.1007/s13239-024-00765-8, Eq. (3).
// The R,L,K branch implements the signed Q*abs(Q) extension for reverse
// flow. Length is the effective stenosis length, not the graft length.
inline StenosisParameters stenosis_parameters(const Stenosis& s) {
    for (double x : {s.length_m, s.diameter_m, s.density_kg_m3, s.viscosity_pa_s})
        if (!(std::isfinite(x) && x>0))
            throw std::invalid_argument("Stenosis needs positive finite SI parameters");
    const double fraction=s.diameter_reduction;
    if (!(fraction>0 && fraction<1))
        throw std::invalid_argument("Stenosis diameter_reduction must be strictly between 0 and 1");
    constexpr double pi=3.14159265358979323846, scale=133.322*1e6;
    constexpr double kt=1.52, ku=1.2;
    const double d=s.diameter_m, a0=.25*pi*d*d, throat=1-fraction;
    const double area_ratio=1/(throat*throat);
    // Avoid cancellation in (A0/As - 1) for small reductions.
    const double jump=fraction*(2-fraction)*area_ratio;
    const double kv=32*(.83*s.length_m/d+1.64*throat)*area_ratio*area_ratio;
    const double r=kv*s.viscosity_pa_s/(a0*d);
    const double l=s.density_kg_m3*ku*s.length_m/a0;
    const double k=.5*s.density_kg_m3*kt*(jump/a0)*(jump/a0);
    const StenosisParameters result{r/scale,l/scale,k/(scale*1e6)};
    for (double x : {result.resistance,result.inertance,result.quadratic_loss})
        if (!(std::isfinite(x) && x>0))
            throw std::invalid_argument("Unrepresentable stenosis parameters");
    return result;
}

} // namespace eon::cardio
