#pragma once
#include <eoncardio0d/experimental/cvsim21.hpp>
#include <optional>

namespace eon::cardio::experimental::cvsim21 {

// Continuous ZOH IPFM. This is a NEW timing convention, not a replacement
// for the verified sample-count source clock. Phase integrates HR/60;
// if a refractory/pending-AV constraint blocks firing, saturate at one.
// Atrial pulses never overlap; a ventricular pulse waits until the previous
// ventricular relaxation is complete. Latch inotropy only at V onset.
class EventClock {
    Parameters p_;
    double t_=0,phase_=0,a_=0,ta_=0,pr_=0,v_=0,tv_=0;
    bool ventricular_started_=false;
    double pending_v_=0,pending_tv_=0;
    std::array<double,2> latched_{};
    std::size_t na_=1,nv_=0;
    static constexpr double inf=std::numeric_limits<double>::infinity();
    static constexpr double eps=2e-12;
    static double pulse(double age,double duration){
        if(age<=0||age>=1.5*duration)return 0.;
        if(age<=duration)return .5*(1-std::cos(pi*age/duration));
        return .5*(1+std::cos(2*pi*(age-duration)/duration));
    }
    double atrial_due(double hr)const{
        if(!(hr>0&&std::isfinite(hr)))throw std::invalid_argument("Invalid IPFM input HR");
        double due=std::max(t_+std::max(0.,1-phase_)*60/hr,a_+1.5*ta_);
        if(std::isfinite(pending_v_))due=std::max(due,pending_v_);
        return due;
    }
public:
    struct Events {
        bool atrium=false,ventricle=false;
        double rr=0,phase=0;
    };
    explicit EventClock(const Parameters& p):p_(p){
        for(auto i:{43,44,45,46,49,50,51,52,90,118,119,120})
            if(!(std::isfinite(p_[static_cast<std::size_t>(i)])&&p_[static_cast<std::size_t>(i)]>0))
                throw std::invalid_argument("Invalid IPFM parameters");
        const double s=std::sqrt(60/p_[90]);
        ta_=p_[119]*s;tv_=pending_tv_=p_[120]*s;pr_=pending_v_=p_[118]*s;
        latched_={p_[46],p_[52]};
    }
    double time()const{return t_;}
    double phase()const{return phase_;}
    double last_a()const{return a_;}
    double last_v()const{return ventricular_started_?v_:-pr_;}
    bool ventricular_started()const{return ventricular_started_;}
    double ta()const{return ta_;}
    double tv()const{return tv_;}
    double pr()const{return pr_;}
    double pending_v()const{return pending_v_;}
    std::size_t atrial_count()const{return na_;}
    std::size_t ventricular_count()const{return nv_;}
    const std::array<double,2>& latched()const{return latched_;}
    double next_boundary(double hr)const{
        double b=std::min(atrial_due(hr),pending_v_);
        for(double x:{a_+ta_,a_+1.5*ta_})if(x>t_+eps)b=std::min(b,x);
        if(ventricular_started_)
            for(double x:{v_+tv_,v_+1.5*tv_})if(x>t_+eps)b=std::min(b,x);
        return b;
    }
    // Evaluate the old pulse segment at any RK/TR trial time before the
    // next event, including its left limit. Never mutate during a trial.
    std::array<double,4> compliance(double t)const{
        const double aa=pulse(t-a_,ta_),vv=ventricular_started_?pulse(t-v_,tv_):0.;
        const auto C=[](double cd,double cs,double y){return 1/(1/cd+(1/cs-1/cd)*y);};
        return {C(p_[43],p_[44],aa),C(p_[45],latched_[0],vv),
                C(p_[49],p_[50],aa),C(p_[51],latched_[1],vv)};
    }
    Events accept(double end,double hr,const std::array<double,2>& effect){
        if(!std::isfinite(end)||!(end>t_)||end>next_boundary(hr)+eps||
           !(effect[0]>0&&effect[1]>0&&finite(effect)))
            throw std::invalid_argument("Invalid event-clock segment");
        const double due=atrial_due(hr);
        phase_=std::min(1.,phase_+(end-t_)*hr/60);t_=end;
        Events event;event.phase=phase_;
        // At a simultaneous event the previously scheduled V fires first.
        if(pending_v_<=end+eps){
            if(ventricular_started_&&end<v_+1.5*tv_-eps)
                throw std::logic_error("Ventricular refractory violation");
            v_=end;tv_=pending_tv_;latched_=effect;ventricular_started_=true;
            pending_v_=inf;++nv_;event.ventricle=true;
        }
        if(due<=end+eps){
            if(phase_<1-1e-9||std::isfinite(pending_v_)||end<a_+1.5*ta_-eps)
                throw std::logic_error("Atrial refractory/phase violation");
            const double rr=end-a_,s=std::sqrt(rr);
            a_=end;ta_=p_[119]*s;pr_=p_[118]*s;pending_tv_=p_[120]*s;
            pending_v_=end+pr_;
            if(ventricular_started_)pending_v_=std::max(pending_v_,v_+1.5*tv_);
            phase_=0;++na_;event.atrium=true;event.rr=rr;
        }
        return event;
    }
};
} // namespace eon::cardio::experimental::cvsim21
