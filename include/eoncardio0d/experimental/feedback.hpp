#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <limits>
#include <stdexcept>
#include <vector>
#include <utility>

namespace eon::cardio::experimental {

// Sampled causal controller. Targets are left-held until their delayed
// activation time. A constant prehistory is explicit. Exact integration
// between changes avoids interpolating future pressure observations.
class DelayedFirstOrder {
public:
    DelayedFirstOrder(double t0,double value,double prehistory_target,
            double tau_s,double delay_s,double lower,double upper)
        : time_(t0),value_(value),tau_(tau_s),delay_(delay_s),lo_(lower),hi_(upper) {
        if(!std::isfinite(t0)||!std::isfinite(value)||!std::isfinite(tau_s)||
           !std::isfinite(delay_s)||!std::isfinite(lower)||!std::isfinite(upper)||
           !(tau_s>0&&delay_s>=0&&upper>=lower&&value>=lower&&value<=upper))
            throw std::invalid_argument("Invalid delayed first-order state");
        target_=bounded(prehistory_target);
    }
    double value() const noexcept {return value_;}
    double time_s() const noexcept {return time_;}
    std::size_t pending() const noexcept {return pending_.size();}
    // The immutable law parameters are checked by the owning model's
    // configuration identity. This is the mutable causal history only.
    struct Snapshot {
        double time,value,target;
        std::vector<std::pair<double,double>> pending;
    };
    Snapshot snapshot()const{
        Snapshot s{time_,value_,target_,{}};
        for(const auto& x:pending_)s.pending.emplace_back(x.time,x.target);
        return s;
    }
    void restore(const Snapshot& s){
        const auto valid=[&](double v){return std::isfinite(v)&&v>=lo_&&v<=hi_;};
        if(!std::isfinite(s.time)||!valid(s.value)||!valid(s.target))
            throw std::invalid_argument("Invalid delayed effector snapshot");
        std::deque<Change> queue;
        double previous=s.time;
        for(const auto& p:s.pending){
            if(!std::isfinite(p.first)||p.first<=s.time||p.first<previous||!valid(p.second))
                throw std::invalid_argument("Invalid delayed effector queue");
            queue.push_back({p.first,p.second});previous=p.first;
        }
        pending_.swap(queue);time_=s.time;value_=s.value;target_=s.target;
    }
    // Advance with the previously observed signal, then register the newly
    // sampled target. The target measured at t cannot affect any t'<t.
    double advance(double t,double new_target) {
        const double y=bounded(new_target);
        const double activation=t+delay_;
        if(!std::isfinite(t)||!(t>time_)||!std::isfinite(activation))
            throw std::invalid_argument("Invalid feedback sample time");
        while(!pending_.empty()&&pending_.front().time<=t) {
            evolve(pending_.front().time);
            target_=pending_.front().target; pending_.pop_front();
        }
        evolve(t);
        if(delay_==0||activation==t) target_=y;
        else pending_.push_back({activation,y});
        return value_;
    }
private:
    struct Change {double time,target;};
    double time_,value_,tau_,delay_,lo_,hi_,target_;
    std::deque<Change> pending_;
    double bounded(double v) const {
        if(!std::isfinite(v)) throw std::invalid_argument("Nonfinite feedback target");
        return std::clamp(v,lo_,hi_);
    }
    void evolve(double t) {
        // Convex exact update; expm1 preserves small-step accuracy.
        const double w=-std::expm1(-(t-time_)/tau_);
        value_=std::clamp((1-w)*value_+w*target_,lo_,hi_);
        time_=t;
    }
};

// Separate physiological clock: integrate cycles, not fmod(t,60/HR).
// New heart rate is applied only after the timestamp at which it is sampled.
class PhaseClock {
public:
    PhaseClock(double t0,double initial_hr,double initial_phase=0)
        : time_(t0),hr_(initial_hr),phase_(initial_phase) {
        if(!std::isfinite(t0)||!valid_hr(hr_)||!std::isfinite(phase_)||
           !(phase_>=0&&phase_<1)) throw std::invalid_argument("Invalid phase clock");
    }
    std::uint64_t advance(double t,double next_hr) {
        if(!std::isfinite(t)||!(t>time_)||!valid_hr(next_hr))
            throw std::invalid_argument("Invalid phase-clock update");
        const double total=phase_+(t-time_)*(hr_/60.);
        const double crossed=std::floor(total);
        // Convert only if representable; double rounds UINT64_MAX to 2^64.
        if(!std::isfinite(total)||crossed>=std::ldexp(1.,64))
            throw std::overflow_error("Phase clock overflow");
        const auto n=static_cast<std::uint64_t>(crossed);
        if(n>std::numeric_limits<std::uint64_t>::max()-cycles_)
            throw std::overflow_error("Phase clock cycle overflow");
        phase_=total-crossed; cycles_+=n; time_=t; hr_=next_hr;
        return n;
    }
    double phase() const noexcept {return phase_;}
    double time_s() const noexcept {return time_;}
    double hr() const noexcept {return hr_;}
    std::uint64_t cycles() const noexcept {return cycles_;}
private:
    double time_,hr_,phase_;
    std::uint64_t cycles_=0;
    static bool valid_hr(double hr) {return std::isfinite(hr)&&hr>0;}
};
} // namespace eon::cardio::experimental
