#pragma once
#include "model.hpp"

namespace eon::cardio::experimental::meanloop::curcio {

// Table 3 inputs in the paper's L, min and mmHg. The integrator always
// uses mL and s. A coefficient has one conversion site, including the valve.
struct Inputs {
    double v0, p0, k, rv, ca, cv, va_zero, cut, sat, pa_set, total;
    double hr_min, hr_max, work_min, work_max, r_min, r_max, vv_min, vv_max, refill;
};

struct System {
    TunedModel model;
    State initial;
};

inline Coefficients coefficients(const Inputs& p, bool base10=false) {
    if(!std::isfinite(p.cut) || p.cut<=0 || !std::isfinite(p.sat) || p.sat<=0 ||
       !std::isfinite(p.hr_max) || p.hr_max<=0)
        throw std::domain_error("invalid feedback or peak heart rate");
    return Coefficients({p.p0,1000*p.v0,p.k/1000,1000*p.cv,p.work_min,p.work_max,
        2*(base10 ? 1. : std::log(10.))/p.sat,60/(2*std::acos(-1.)*p.cut),
        1000*p.ca,1000*p.va_zero,1000*p.vv_min,1000*p.vv_max,
        p.hr_min/60,p.hr_max/60,.06*p.r_min,.06*p.r_max,.06*p.rv,48/p.hr_max,p.pa_set});
}

// Eqs. 57-59 make the vascular and effector rates zero initially. Neither
// end-volume relaxation rate is constrained to vanish by that assignment.
inline System prepare(const Inputs& in, bool base10=false) {
    TunedModel model{1,in.refill/.06,0,coefficients(in,base10)};
    const auto& p=calibration(model.parameters);
    const double va=p.va_zero+p.ca*p.pa_set;
    State x{p.v0,p.v0,va,1000*in.total-va,.5,0,0};
    const auto o=model.observe(x);
    model.reference_cvp=o.pv;
    x[1]+=o.cap/o.hz;
    (void)model.rhs(x,0);
    return {model,x};
}

} // namespace eon::cardio::experimental::meanloop::curcio
