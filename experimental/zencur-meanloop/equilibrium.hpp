#pragma once
#include "model.hpp"

namespace eon::cardio::experimental::meanloop {
namespace detail {
// Fixed total volume and drive. For stroke u, the vascular balances give
// Pa - Pv = R f u. Inverting the open filling map then gives
// z = exp(k (ES - V0)) - 1. A feasible stroke has z >= 0. Ejection can
// be limited by either complete emptying to V0 or the available work.
template<class T>
inline State fixed_drive(const BasicModel<T>& model,double total,double s) {
    const auto& p=calibration(model.parameters);
    const double venous_zero=p.unstressed(s);
    const auto o=model.observe({p.v0,p.v0,p.va_zero,venous_zero,s,0,0});
    const double excess=total-p.va_zero-venous_zero, compliance=p.ca+p.cv;
    const double rf=o.resistance*o.hz;
    auto state=[&](double u,double es) -> State {
        const double pv=(excess-p.ca*rf*u)/compliance;
        const double va=p.va_zero+p.ca*(pv+rf*u);
        return {es,es+u,va,total-va,s,0,0};
    };
    // The no-inflow branch also covers a zero or negative P0 + Pv.
    if(excess<=0 || o.hz==0) return state(0,p.v0);

    const double fill=p.k*(1/o.hz-p.systole)/p.rv;
    double lo=0,hi=excess/(p.ca*rf);
    double es=p.v0+std::log1p(excess/(compliance*p.p0))/p.k;
    for(int n=0;n<80;++n) {
        const double u=lo+(hi-lo)/2;
        if(u==lo || u==hi) break;
        const double pv=(excess-p.ca*rf*u)/compliance;
        const double h=-std::expm1(-fill*(p.p0+pv));
        const double z=pv/p.p0+(1+pv/p.p0)*std::expm1(-p.k*u)/h;
        if(z<0) { hi=u; continue; }
        const double a=std::log1p(z)/p.k;
        const double gap=pv+rf*u-p.p0*std::expm1(p.k*(a+u));
        if(gap<=o.work || (gap-o.work)*u<=o.work*a) {
            lo=u;
            es=p.v0+a;
        } else hi=u;
    }
    return state(lo,es);
}
} // namespace detail

// A zero-input steady state. The optional drive is used only when
// feedback is disabled. A small residual does not establish stability.
template<class T>
inline State equilibrium(const BasicModel<T>& model,double total,double drive=.5) {
    if(!std::isfinite(total) || total<=0 || model.refill_gain!=0 ||
       !std::isfinite(drive) || drive<0 || drive>1)
        throw std::domain_error("expected positive total, no refill and drive in [0,1]");
    if(model.feedback) {
        // The effector target is in [0,1], so the two ends bracket a root.
        double lo=0,hi=1;
        for(int n=0;n<64;++n) {
            const double s=(lo+hi)/2;
            if(s==lo || s==hi) break;
            const auto x=detail::fixed_drive(model,total,s);
            const double rate=model.rhs(x,0)[4];
            if(rate==0) { lo=hi=s; break; }
            if(rate>0) lo=s;
            else hi=s;
        }
        drive=(lo+hi)/2;
    }
    const auto x=detail::fixed_drive(model,total,drive);
    const auto rate=model.rhs(x,0);
    if(!(std::abs(x[2]+x[3]-total)<=1e-8))
        throw std::domain_error("steady-state inventory mismatch");
    for(double v:rate)
        if(!(std::abs(v)<=1e-8)) throw std::domain_error("steady-state residual too large");
    return x;
}
} // namespace eon::cardio::experimental::meanloop
