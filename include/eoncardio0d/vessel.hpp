#pragma once

#include <cmath>
#include <initializer_list>
#include <stdexcept>

namespace eon::cardio {

// Uniform circular segment at a specified reference transmural pressure.
// Parabolic velocity profile, small excursions about the reference radius.
// Drost & Drost (2025), doi:10.1007/s13239-024-00765-8, Appendix C.
struct UniformVessel {
    double length_m, radius_m, wall_m, young_pa;
    double density_kg_m3, viscosity_pa_s;
};

struct VesselParameters {
    double resistance, inertance, compliance; // mmHg s/mL, mmHg s²/mL, mL/mmHg
    double reference_volume_ml;
};

inline VesselParameters vessel_parameters(const UniformVessel& v) {
    for (double x : {v.length_m, v.radius_m, v.wall_m, v.young_pa,
                     v.density_kg_m3, v.viscosity_pa_s})
        if (!(std::isfinite(x) && x > 0))
            throw std::invalid_argument("UniformVessel needs positive finite SI parameters");
    constexpr double pi = 3.14159265358979323846;
    constexpr double scale = 133.322 * 1e6; // Pa/mmHg times mL/m³
    const double area = pi*v.radius_m*v.radius_m;
    const double volume = area*v.length_m;
    const double r = 8*v.viscosity_pa_s*v.length_m/(area*v.radius_m*v.radius_m);
    const double l = v.density_kg_m3*v.length_m/area;
    const double c = 1.5*volume*v.radius_m/(v.young_pa*v.wall_m);
    const VesselParameters result{r/scale, l/scale, c*scale, volume*1e6};
    for (double x : {result.resistance, result.inertance, result.compliance, result.reference_volume_ml})
        if (!(std::isfinite(x) && x > 0))
            throw std::invalid_argument("Unrepresentable uniform vessel parameters");
    return result;
}

} // namespace eon::cardio
