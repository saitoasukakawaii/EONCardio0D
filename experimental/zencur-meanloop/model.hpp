#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
namespace eon::cardio::experimental::meanloop {
using State = std::array<double,7>; // ES, ED, Va, Vv, S, net external volume, refill volume
struct Model {
    // Zenker 2007 Table 2 and Fig. 9; signed circulation per Curcio 2020 Eq. 46.
    double contractility_scale=1, refill_gain=0, reference_cvp=0;
    struct Obs {double pa,pv,hz,resistance,work,co,cap,refill;};
    Obs observe(const State& x) const {
        for(double v:x) if(!std::isfinite(v)) throw std::domain_error("nonfinite state");
        if(x[0]<7.14 || x[1]<7.14 || x[2]<0 || x[3]<0 || x[4]<0 || x[4]>1 ||
           !std::isfinite(contractility_scale) || contractility_scale<=0 ||
           !std::isfinite(refill_gain) || refill_gain<0 || !std::isfinite(reference_cvp))
            throw std::domain_error("invalid mean-loop state or parameter");
        const double s=x[4], pa=(x[2]-700)/4, pv=(x[3]-(3100-400*s))/111;
        const double hz=2./3+(3-2./3)*s, r=.5335+(2.134-.5335)*s;
        return {pa,pv,hz,r,contractility_scale*(25.9+(103.8-25.9)*s),
                hz*(x[1]-x[0]),(pa-pv)/r,refill_gain*(reference_cvp-pv)};
    }
    State rhs(const State& x,double external) const {
        if(!std::isfinite(external)) throw std::domain_error("invalid external flow");
        const auto o=observe(x);
        constexpr double p0=2.03, v0=7.14, k=.066, rv=.0025;
        const double ped=p0*std::expm1(k*(x[1]-v0));
        const double gap=o.pa-ped;
        // Avoid division by an arbitrarily small pressure gap at saturated ejection.
        const double es=(gap<=o.work) ? v0 : std::max(v0,x[1]-o.work*(x[1]-v0)/gap);
        double ed=x[0];
        if(o.pv>p0*std::expm1(k*(x[0]-v0))) {
            const double dt=1/o.hz-4./15, q=p0/(p0+o.pv);
            const double decay=std::exp(-k*(p0+o.pv)*dt/rv);
            ed=v0-std::log(decay*std::exp(-k*(x[0]-v0))+(1-decay)*q)/k;
        }
        const double z=.1838*(o.pa-70), e=std::exp(-std::abs(z));
        const double target=z>=0?e/(1+e):1/(1+e);
        const double da=o.co-o.cap; // not literal Zenker Eq.20/24
        return {(es-x[0])*o.hz,(ed-x[1])*o.hz,da,-da+external+o.refill,
                (target-x[4])/20,external+o.refill,o.refill};
    }
};
inline State add(const State& x,const State& y,double h) {
    State z{}; for(std::size_t i=0;i<z.size();++i) z[i]=x[i]+h*y[i]; return z;
}
inline State rk4(const Model& m,const State& x,double h,double external) {
    if(!std::isfinite(h) || h<=0) throw std::domain_error("invalid step");
    const auto a=m.rhs(x,external), b=m.rhs(add(x,a,h/2),external),
               c=m.rhs(add(x,b,h/2),external), d=m.rhs(add(x,c,h),external);
    State y=x; for(std::size_t i=0;i<y.size();++i) y[i]+=h*(a[i]+2*b[i]+2*c[i]+d[i])/6;
    (void)m.observe(y); return y;
}
}
