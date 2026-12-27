#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>
namespace eon::cardio::experimental::meanloop {
using State = std::array<double,7>; // ES, ED, Va, Vv, S, net external volume, refill volume

// Distinct, immutable parameter sets. Keep the original rounded fixture
// alongside the numerical values in Zenker et al. (2007), Text S1.
enum class Parameters { table, text_s1 };
struct Calibration {
    double p0, v0, k, cv, work_min, work_max, gain, tau;
    // mL, s and mmHg. Defaults preserve the two Zenker profiles.
    double ca=4, va_zero=700, vv_min=2700, vv_max=3100;
    double hz_min=2./3, hz_max=3, r_min=.5335, r_max=2.134;
    double rv=.0025, systole=4./15, pa_set=70;
    double unstressed(double s) const { return vv_max-(vv_max-vv_min)*s; }
};
inline Calibration calibration(Parameters which) {
    switch (which) {
    case Parameters::table:
        return {2.03,7.14,.066,111,25.9,103.8,.1838,20.};
    case Parameters::text_s1:
        return {2.0324752955106176,7.144138964462638,.0656531511587801,111.11,
                34.5/1.33,138./1.33,4.595119850/25,1/(6.2831853071795864769*.008)};
    }
    throw std::invalid_argument("unknown mean-loop parameter set");
}

// Check a freely specified calibration once, outside the integration loop.
// The two venous endpoints are values at drive 1 and 0. Preserve their
// order even for a perturbation that reverses this particular response.
class Coefficients {
    Calibration p_;
public:
    explicit Coefficients(Calibration p) : p_(p) {
        for(double v:{p.p0,p.k,p.cv,p.work_min,p.work_max,p.gain,p.tau,p.ca,
                      p.hz_max,p.r_min,p.r_max,p.rv,p.systole,p.pa_set})
            if(!std::isfinite(v) || v<=0) throw std::domain_error("invalid positive coefficient");
        for(double v:{p.v0,p.va_zero,p.vv_min,p.vv_max,p.hz_min})
            if(!std::isfinite(v) || v<0) throw std::domain_error("invalid nonnegative coefficient");
        if(p.hz_min>p.hz_max || p.r_min>p.r_max || p.work_min>p.work_max ||
           p.systole>=1/p.hz_max)
            throw std::domain_error("invalid mean-loop range or systole");
    }
    const Calibration& get() const { return p_; }
};
inline const Calibration& calibration(const Coefficients& c) { return c.get(); }

template<class Inputs> struct BasicModel {
    // Zenker 2007 Table 2 and Fig. 9; signed circulation per Curcio 2020 Eq. 46.
    double contractility_scale=1, refill_gain=0, reference_cvp=0;
    Inputs parameters{};
    bool feedback=true; // false holds the effector at its initial value
    double resistance_scale=1; // Text S1 do3dsim_hp.m, both arteriolar limits
    struct Obs {double pa,pv,hz,resistance,work,co,cap,refill;};
    double resistance(double drive) const {
        const auto& p=calibration(parameters);
        return resistance_scale*(p.r_min+(p.r_max-p.r_min)*drive);
    }
    Obs observe(const State& x) const {
        const auto& p=calibration(parameters);
        for(double v:x) if(!std::isfinite(v)) throw std::domain_error("nonfinite state");
        if(x[0]<p.v0 || x[1]<p.v0 || x[2]<0 || x[3]<0 || x[4]<0 || x[4]>1 ||
           !std::isfinite(contractility_scale) || contractility_scale<=0 ||
           !std::isfinite(refill_gain) || refill_gain<0 || !std::isfinite(reference_cvp))
            throw std::domain_error("invalid mean-loop state or parameter");
        const double s=x[4], pa=(x[2]-p.va_zero)/p.ca, pv=(x[3]-p.unstressed(s))/p.cv;
        const double hz=p.hz_min+(p.hz_max-p.hz_min)*s, r=resistance(s);
        if(!std::isfinite(r) || r<=0) throw std::domain_error("invalid arteriolar resistance");
        const Obs o{pa,pv,hz,r,contractility_scale*(p.work_min+(p.work_max-p.work_min)*s),
                    hz*(x[1]-x[0]),(pa-pv)/r,refill_gain*(reference_cvp-pv)};
        for(double v:{o.pa,o.pv,o.hz,o.work,o.co,o.cap,o.refill})
            if(!std::isfinite(v)) throw std::domain_error("nonfinite mean-loop observable");
        return o;
    }
    State rhs(const State& x,double external) const {
        if(!std::isfinite(external)) throw std::domain_error("invalid external flow");
        const auto o=observe(x);
        const auto& p=calibration(parameters);
        const double p0=p.p0, v0=p.v0, k=p.k, rv=p.rv;
        const double ped=p0*std::expm1(k*(x[1]-v0));
        const double pes=p0*std::expm1(k*(x[0]-v0));
        if(!std::isfinite(ped) || !std::isfinite(pes))
            throw std::domain_error("nonfinite ventricular pressure");
        const double gap=o.pa-ped;
        // Avoid division by an arbitrarily small pressure gap at saturated ejection.
        const double es=(gap<=o.work) ? v0 : std::max(v0,x[1]-o.work*(x[1]-v0)/gap);
        double ed=x[0];
        // The diode can remain closed for negative venous pressures.
        // Test before evaluating the open-valve logarithm (2019 correction).
        if(o.hz>0 && o.pv>pes) {
            const double dt=1/o.hz-p.systole, q=p0/(p0+o.pv);
            const double decay=std::exp(-k*(p0+o.pv)*dt/rv);
            ed=v0-std::log(decay*std::exp(-k*(x[0]-v0))+(1-decay)*q)/k;
        }
        const double z=p.gain*(o.pa-p.pa_set), e=std::exp(-std::abs(z));
        const double target=z>=0?e/(1+e):1/(1+e);
        // Eq. 18-19 flow directions and Text S1 arterial balance, line 76.
        const double da=o.co-o.cap;
        return {(es-x[0])*o.hz,(ed-x[1])*o.hz,da,-da+external+o.refill,
                feedback ? (target-x[4])/p.tau : 0.,external+o.refill,o.refill};
    }
};
using Model=BasicModel<Parameters>;
using TunedModel=BasicModel<Coefficients>;
inline State add(const State& x,const State& y,double h) {
    State z{}; for(std::size_t i=0;i<z.size();++i) z[i]=x[i]+h*y[i]; return z;
}
struct StepStats {
    std::size_t splits=0;
    unsigned max_depth=0;
    std::size_t vascular_splits=0;
    double max_pair_defect=0; // raw venous discrepancy at a vascular join (mL)
};
namespace detail {
template<class T>
inline State rk4_interval(const BasicModel<T>& m,const State& x,double h,double external,
                          StepStats* stats,unsigned depth) {
    const auto a=m.rhs(x,external); // Reject inadmissible initial data unconditionally.
    const auto& p=calibration(m.parameters);
    const double v0=p.v0;
    auto outside=[v0](const State& v) {
        // These bounds are invariant under the continuous equations. Other
        // failures (including a negative reservoir) still go through observe().
        return (v[0]<v0 || v[1]<v0 || v[4]<0 || v[4]>1) &&
               std::isfinite(v[0]) && std::isfinite(v[1]) && std::isfinite(v[4]) &&
               v[2]>=0 && v[3]>=0;
    };
    auto split=[&] {
        if(depth>=16 || h/2==0) throw std::domain_error("mean-loop subdivision limit reached");
        if(stats) {
            ++stats->splits;
            stats->max_depth=std::max(stats->max_depth,depth+1);
        }
        const auto mid=rk4_interval(m,x,h/2,external,stats,depth+1);
        return rk4_interval(m,mid,h/2,external,stats,depth+1);
    };
    // With the drive and pump held fixed, the pressure difference relaxes
    // at rate (1/Ca + 1/Cv)/R. Limit this mode before attempting any
    // intermediate stage. The drive can decrease by at most h/tau.
    const double low=m.feedback?std::max(0.,x[4]-h/p.tau):x[4];
    if(h*(1/p.ca+1/p.cv)>m.resistance(low)) {
        if(stats) ++stats->vascular_splits;
        auto y=split();
        if(m.refill_gain==0) {
            // Constant external flow gives an exact affine invariant.
            // Account for the arterial change once per joined pair so
            // rounding in the two reservoirs cannot grow over millions
            // of substeps. Reject a discrepancy larger than roundoff.
            const double vv=x[3]+std::fma(h,external,x[2]-y[2]);
            const double defect=std::abs(y[3]-vv);
            const double scale=std::max({1.,x[2],x[3],y[2],y[3]});
            if(!(defect<=64*std::numeric_limits<double>::epsilon()*scale) ||
               !std::isfinite(vv) || vv<0)
                throw std::domain_error("invalid vascular pair balance");
            if(stats) stats->max_pair_defect=std::max(stats->max_pair_defect,defect);
            y[3]=vv;
        }
        return y;
    }
    // At the transition between saturated and work-limited ejection,
    // classical RK4 can propose ES < V0 in a stage even from a valid state.
    // Recompute the entire interval with the same constant forcing.
    auto stage=add(x,a,h/2);
    if(outside(stage)) return split();
    const auto b=m.rhs(stage,external);
    stage=add(x,b,h/2);
    if(outside(stage)) return split();
    const auto c=m.rhs(stage,external);
    stage=add(x,c,h);
    if(outside(stage)) return split();
    const auto d=m.rhs(stage,external);
    State y=x; for(std::size_t i=0;i<y.size();++i) y[i]+=h*(a[i]+2*b[i]+2*c[i]+d[i])/6;
    if(outside(y)) return split();
    (void)m.observe(y); return y;
}
} // namespace detail
template<class T>
inline State rk4(const BasicModel<T>& m,const State& x,double h,double external,StepStats* stats) {
    if(!std::isfinite(h) || h<=0) throw std::domain_error("invalid step");
    return detail::rk4_interval(m,x,h,external,stats,0);
}
template<class T>
inline State rk4(const BasicModel<T>& m,const State& x,double h,double external) {
    return rk4(m,x,h,external,nullptr);
}
}
