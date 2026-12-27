#pragma once
#include "model.hpp"

namespace eon::cardio::experimental::meanloop {

// A difference between two discrete solutions, not a global error bound.
// The unscaled difference also works at switches where h^4 extrapolation
// need not hold. Keep the two half steps without extrapolating the state.
struct ErrorLimits {
    double volume_ml=1e-4;
    double pressure_mmhg=1e-4;
    double rate_bpm=1e-4;
    double flow_ml_s=1e-4;
    double drive=1e-6;
    unsigned max_depth=12;
};
struct AccuracyStats {
    std::size_t checks=0, rejected=0;
    unsigned depth=0;
    double largest_ratio=0, accepted_ratio=0, max_ledger_error_ml=0;
    StepStats safety; // all RK4 evaluations, including discarded trials
};

namespace detail {
template<class T>
double discrepancy(const BasicModel<T>& m, const State& x, const State& y,
                   const ErrorLimits& lim) {
    const auto a=m.observe(x), b=m.observe(y);
    double ratio=std::max({std::abs(a.pa-b.pa)/lim.pressure_mmhg,
                           std::abs(a.pv-b.pv)/lim.pressure_mmhg,
                           60*std::abs(a.hz-b.hz)/lim.rate_bpm,
                           std::abs(a.co-b.co)/lim.flow_ml_s,
                           std::abs(a.cap-b.cap)/lim.flow_ml_s,
                           std::abs(a.refill-b.refill)/lim.flow_ml_s});
    for(std::size_t j=0;j<x.size();++j)
        ratio=std::max(ratio,std::abs(x[j]-y[j])/(j==4 ? lim.drive : lim.volume_ml));
    return ratio;
}

inline double ledger_error(const State& x,const State& y,double h,double input) {
    const double stock=(y[2]-x[2])+(y[3]-x[3]);
    const double net=y[5]-x[5], refill=y[6]-x[6];
    return std::max(std::abs(stock-net),std::abs(net-refill-h*input));
}

template<class T>
State controlled_interval(const BasicModel<T>& m,const State& x,double h,double external,
                          const ErrorLimits& lim,AccuracyStats& stats,unsigned depth) {
    if(h/2==0) throw std::domain_error("step-control underflow");
    const auto coarse=rk4(m,x,h,external,&stats.safety);
    const auto mid=rk4(m,x,h/2,external,&stats.safety);
    const auto fine=rk4(m,mid,h/2,external,&stats.safety);
    const double ratio=discrepancy(m,coarse,fine,lim);
    ++stats.checks;
    stats.depth=std::max(stats.depth,depth);
    stats.largest_ratio=std::max(stats.largest_ratio,ratio);
    if(ratio<=1) {
        stats.accepted_ratio=std::max(stats.accepted_ratio,ratio);
        stats.max_ledger_error_ml=std::max({stats.max_ledger_error_ml,
            ledger_error(x,mid,h/2,external),ledger_error(mid,fine,h/2,external)});
        return fine;
    }
    ++stats.rejected;
    if(depth>=lim.max_depth) throw std::domain_error("step-control accuracy limit reached");
    const auto left=controlled_interval(m,x,h/2,external,lim,stats,depth+1);
    return controlled_interval(m,left,h/2,external,lim,stats,depth+1);
}
} // namespace detail

// The caller must split the interval at every external-flow discontinuity.
// Model-domain errors propagate, including errors in the coarse trial.
template<class T>
State controlled_rk4(const BasicModel<T>& m,const State& x,double h,double external,
                     AccuracyStats& stats,const ErrorLimits& limits={}) {
    for(double v:{h,limits.volume_ml,limits.pressure_mmhg,limits.rate_bpm,
                  limits.flow_ml_s,limits.drive})
        if(!std::isfinite(v) || v<=0) throw std::domain_error("invalid step or error limit");
    if(limits.max_depth>16) throw std::domain_error("step-control depth too large");
    return detail::controlled_interval(m,x,h,external,limits,stats,0);
}
} // namespace eon::cardio::experimental::meanloop
