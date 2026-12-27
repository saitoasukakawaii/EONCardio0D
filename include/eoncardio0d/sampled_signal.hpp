#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>

namespace eon::cardio::diagnostic {

enum class TimeOrder { strictly_increasing, allow_repeated };

struct SignalSummary {
    std::size_t points, repeated_intervals;
    double duration_s, time_mean, sample_mean;
    // Integrals in value units times seconds. Both parts are magnitudes.
    double integral, positive_integral, negative_integral;
};

// Observed values, in acquisition order. Interpolate linearly between
// samples. A discontinuity can be represented by consecutive samples at
// one time if the caller explicitly permits this. There is no wrap and
// no implicit initial sample. For solver stage fluxes use transport().
class SampledSignal {
    struct Sum {
        double value=0., error=0.;
        void add(double term) {
            const double next=value+term;
            error+=std::abs(value)>=std::abs(term) ? (value-next)+term : (term-next)+value;
            value=next;
            if (!std::isfinite(value) || !std::isfinite(error) || !std::isfinite(total()))
                throw std::overflow_error("Sample integral overflow");
        }
        double total() const { return value+error; }
    };
    TimeOrder order_;
    std::size_t n_=0, repeated_=0;
    double first_=0., time_=0., last_=0., scale_=0.;
    Sum net_, positive_, negative_, scaled_;

public:
    explicit SampledSignal(TimeOrder order=TimeOrder::strictly_increasing) : order_(order) {}

    void append(double time_s, double value) {
        if (!std::isfinite(time_s) || !std::isfinite(value))
            throw std::invalid_argument("Nonfinite signal sample");
        if (!n_) {
            first_=time_=time_s;
            last_=value;
            scale_=std::abs(value);
            if (scale_>0.) scaled_.add(value/scale_);
            n_=1;
            return;
        }
        if (time_s<time_ || (time_s==time_ && order_!=TimeOrder::allow_repeated))
            throw std::invalid_argument("Invalid signal time order");
        if (n_==std::numeric_limits<std::size_t>::max() || !std::isfinite(time_s-first_))
            throw std::overflow_error("Signal length overflow");
        const double dt=time_s-time_;
        auto net=net_, pos=positive_, neg=negative_;
        const double middle=std::max(std::abs(last_),std::abs(value))<=
                            .5*std::numeric_limits<double>::max()
                            ? .5*(last_+value) : .5*last_+.5*value;
        net.add(dt*middle);
        if (last_>=0 && value>=0) {
            pos.add(dt*middle);
        } else if (last_<=0 && value<=0) {
            neg.add(-dt*middle);
        } else {
            // Split at the zero crossing. Scale before addition, so
            // opposite finite endpoint values never need to be subtracted.
            const double p=std::max(last_,value), q=-std::min(last_,value);
            const double scale=std::max(p,q), denom=p/scale+q/scale;
            pos.add((dt*((p/scale)/denom))*(.5*p));
            neg.add((dt*((q/scale)/denom))*(.5*q));
        }
        // Store a compensated sum of normalized samples. The unscaled
        // sum can overflow even when the arithmetic mean is finite.
        if (std::abs(value)>scale_) {
            const double ratio=scale_/std::abs(value);
            scaled_.value*=ratio;
            scaled_.error*=ratio;
            scale_=std::abs(value);
        }
        if (scale_>0.) scaled_.add(value/scale_);
        net_=net;
        positive_=pos;
        negative_=neg;
        time_=time_s;
        last_=value;
        if (dt==0.) ++repeated_;
        ++n_;
    }

    SignalSummary summary() const {
        if (!(time_>first_)) throw std::invalid_argument("Signal has no positive duration");
        const double duration=time_-first_;
        const double mean=net_.total()/duration;
        if (!std::isfinite(mean)) throw std::overflow_error("Time mean overflow");
        const double sample=scale_*(scaled_.total()/static_cast<double>(n_));
        if (!std::isfinite(sample)) throw std::overflow_error("Signal mean overflow");
        return {n_,repeated_,duration,mean,sample,net_.total(),positive_.total(),negative_.total()};
    }
};

} // namespace eon::cardio::diagnostic
