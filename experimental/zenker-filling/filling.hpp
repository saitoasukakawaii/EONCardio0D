#pragma once
#include <algorithm>
#include <cmath>
#include <stdexcept>
namespace eon::cardio::experimental {
// Zenker et al. (2007), Eqs. 6-13, with the 2019 correction to k3.
// Fixed central venous pressure; ideal inflow diode; mmHg, mL, s.
struct Filling {
    double p0 = 2.03, v0 = 7.14, k = 0.066;
    double resistance = 0.05;
    double advance(double v, double cvp, double duration) const {
        if (!(std::isfinite(p0) && p0>0 && std::isfinite(v0) && v0>=0 &&
              std::isfinite(k) && k>0 && std::isfinite(resistance) && resistance>0 &&
              std::isfinite(v) && v>=0 && std::isfinite(cvp) && cvp>=0 &&
              std::isfinite(duration) && duration>=0))
            throw std::invalid_argument("Invalid passive filling input");
        const double veq = v0 + std::log1p(cvp/p0)/k;
        if (duration==0 || v>=veq) return v;
        const double z = -k*(v-v0), zeq = -k*(veq-v0);
        const double lambda = k*(p0+cvp)/resistance;
        const double w = -std::expm1(-lambda*duration);
        // Solve y'= -lambda*(y-y_eq), y=exp[-k(V-V0)].
        const double mix = (1-w)*std::exp(z) + w*std::exp(zeq);
        const double result = v0-std::log(mix)/k;
        if (!std::isfinite(result)) throw std::runtime_error("Nonfinite passive filling result");
        return std::clamp(result,v,veq);
    }
};
}
