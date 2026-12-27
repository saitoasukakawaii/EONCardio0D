#pragma once

#include <eoncardio0d/sampled_signal.hpp>
#include <optional>

namespace eon::cardio::diagnostic {

struct PhaseIntegral {
    double duration_s, mean_pressure_mmhg;
    double net_ml, forward_ml, reverse_ml, absolute_ml;
};

struct PhaseSummary {
    std::size_t points, repeated_intervals;
    double split_s, duration_s, mean_ml_s, min_ml_s, max_ml_s;
    PhaseIntegral systole, diastole;
    std::optional<double> pulsatility_index, diastolic_systolic_ratio;
    std::optional<double> diastolic_filling_pct, diastolic_resistance_index;
};

// Drost & Drost, doi:10.1007/s13239-024-00765-8, Eqs. (1)-(2).
// Caller supplies a single window from the start of systole to the end
// of diastole, with an explicit transition in the same clock as the data.
// No implicit wrap, smoothing, valve detection or resampling.
class FlowPhases {
    struct Part {
        SampledSignal p, q;
        explicit Part(TimeOrder order) : p(order), q(order) {}
        void append(double t, double pressure, double flow) {
            p.append(t,pressure);
            q.append(t,flow);
        }
        PhaseIntegral summary() const {
            const auto f=q.summary();
            const double magnitude=f.positive_integral+f.negative_integral;
            if (!std::isfinite(magnitude)) throw std::overflow_error("Absolute volume overflow");
            return {f.duration_s,p.summary().time_mean,f.integral,
                    f.positive_integral,f.negative_integral,magnitude};
        }
    };

    double split_, time_=0., pressure_=0., flow_=0., low_=0., high_=0.;
    bool started_=false;
    SampledSignal total_;
    Part sys_, dia_;

    static double interpolate(double a, double b, double u) {
        return std::signbit(a)!=std::signbit(b) ? (1-u)*a+u*b : a+u*(b-a);
    }

    static double checked(double value) {
        if (!std::isfinite(value)) throw std::overflow_error("Flow index overflow");
        return value;
    }

    // Form a*b*c/(x*y*z) without overflowing intermediate products or
    // requiring long double to be wider than double.
    static double ratio(double a, double b, double c, double x, double y, double z) {
        int ea, eb, ec, ex, ey, ez;
        const double top=std::frexp(a,&ea)*std::frexp(b,&eb)*std::frexp(c,&ec);
        const double bot=std::frexp(x,&ex)*std::frexp(y,&ey)*std::frexp(z,&ez);
        return checked(std::ldexp(top/bot,ea+eb+ec-ex-ey-ez));
    }

    void accept(double t, double p, double q) {
        total_.append(t,q);
        if (!started_) {
            if (!(t<split_)) throw std::invalid_argument("Split must follow the first sample");
            low_=high_=q;
        } else if (time_<split_ && t>split_) {
            const double u=(split_-time_)/(t-time_);
            const double ps=interpolate(pressure_,p,u), qs=interpolate(flow_,q,u);
            sys_.append(split_,ps,qs);
            dia_.append(split_,ps,qs);
        }
        // Both parts include all observations at the split. Repeated
        // times have zero measure, but can identify different one-sided limits.
        if (t<=split_) sys_.append(t,p,q);
        if (t>=split_) dia_.append(t,p,q);
        started_=true;
        time_=t;
        pressure_=p;
        flow_=q;
        low_=std::min(low_,q);
        high_=std::max(high_,q);
    }

public:
    explicit FlowPhases(double split_s, TimeOrder order=TimeOrder::strictly_increasing)
        : split_(split_s), total_(order), sys_(order), dia_(order) {
        if (!std::isfinite(split_)) throw std::invalid_argument("Invalid phase split");
    }

    void append(double time_s, double central_pressure_mmhg, double flow_ml_s) {
        // A failure in either channel must leave both clocks unchanged.
        auto next=*this;
        next.accept(time_s,central_pressure_mmhg,flow_ml_s);
        *this=next;
    }

    PhaseSummary summary() const {
        if (!started_ || time_<=split_)
            throw std::invalid_argument("Expected observations on both sides of the split");
        const auto all=total_.summary();
        PhaseSummary m{all.points,all.repeated_intervals,split_,all.duration_s,
                       all.time_mean,low_,high_,sys_.summary(),dia_.summary(),{},{},{},{}};
        const auto& s=m.systole;
        const auto& d=m.diastole;
        const double vs=s.absolute_ml, vd=d.absolute_ml;
        if (all.time_mean!=0.) {
            const double span=high_-low_;
            m.pulsatility_index=checked(std::isfinite(span) ? span/all.time_mean
                                        : high_/all.time_mean-low_/all.time_mean);
        }
        if (vs>0.) m.diastolic_systolic_ratio=checked(vd/vs);
        if (vs>0. || vd>0.) {
            const double scale=std::max(vs,vd);
            m.diastolic_filling_pct=100.*((vd/scale)/(vs/scale+vd/scale));
        }
        if (s.mean_pressure_mmhg!=0. && vs>0. && vd>0.) {
            m.diastolic_resistance_index=ratio(d.mean_pressure_mmhg,vs,d.duration_s,
                                               s.mean_pressure_mmhg,vd,s.duration_s);
        }
        return m;
    }
};

} // namespace eon::cardio::diagnostic
