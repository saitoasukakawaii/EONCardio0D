#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <functional>
#include <stdexcept>
#include <vector>

namespace eon::cardio::experimental {

// Prescribed-drive, one-coordinate unilateral contact. Trial callbacks
// must be deterministic; trial geometry is bounded. This is not yet the
// coupled Network integrator. Endpoint brackets are scanned at max_step;
// unresolved multiple crossings within one scan are not certified absent.
enum class ContactMode { free_motion, lower, upper };
enum class ValveEventKind { lower_impact, upper_impact, lower_release, upper_release };
struct ContactModel {
    double lower=0,upper=1;
    std::function<double(double,double,double)> acceleration; // rad/s^2
    std::function<double(double,double,double)> flow; // mL/s, signed
};
struct ContactState {
    double time_s=0,angle=0,omega=0,forward_ml=0,reverse_ml=0;
    ContactMode mode=ContactMode::free_motion;
    double net_ml()const noexcept{return forward_ml-reverse_ml;}
};
struct ValveEvent {
    ValveEventKind kind;
    double time_s,bracket_left_s,bracket_right_s,angle,omega_before,omega_after;
};
struct EventOptions {
    double max_step_s=1e-4,root_tolerance_s=1e-10;
    std::size_t max_substeps=2000000,max_events=10000;
};
struct ContactAdvance { ContactState state;std::vector<ValveEvent> events;std::size_t accepted_substeps=0; };

namespace contact_detail {
inline void validate(const ContactModel& m,const EventOptions& o) {
    if(!std::isfinite(m.lower)||!std::isfinite(m.upper)||!(m.upper>m.lower)||
       !m.acceleration||!m.flow||!std::isfinite(o.max_step_s)||
       !std::isfinite(o.root_tolerance_s)||!(o.root_tolerance_s>0&&o.max_step_s>=o.root_tolerance_s)||
       !o.max_substeps||!o.max_events)throw std::invalid_argument("Invalid contact model/options");
}
inline double checked(double x){
    if(!std::isfinite(x))throw std::runtime_error("Nonfinite valve trial state");
    return x;
}
inline void valid_state(const ContactModel& m,const ContactState& s){
    for(double x:{s.time_s,s.angle,s.omega,s.forward_ml,s.reverse_ml})checked(x);
    if(s.time_s<0||s.angle<m.lower||s.angle>m.upper||s.forward_ml<0||s.reverse_ml<0||
       (s.mode==ContactMode::lower&&(s.angle!=m.lower||s.omega!=0))||
       (s.mode==ContactMode::upper&&(s.angle!=m.upper||s.omega!=0))||
       (s.mode==ContactMode::free_motion&&((s.angle==m.lower&&s.omega<0)||(s.angle==m.upper&&s.omega>0))))
        throw std::invalid_argument("Invalid initial valve contact state");
}
inline double acceleration(const ContactModel& m,double t,double x,double w){
    return checked(m.acceleration(t,std::clamp(x,m.lower,m.upper),w));
}
inline double flow(const ContactModel& m,double t,double x,double w){
    return checked(m.flow(t,std::clamp(x,m.lower,m.upper),w));
}
struct Rate {double angle,omega,fwd,rev;};
inline Rate rate(const ContactModel& m,const ContactState& y){
    const double q=flow(m,y.time_s,y.angle,y.omega);
    return {y.omega,acceleration(m,y.time_s,y.angle,y.omega),std::max(q,0.),std::max(-q,0.)};
}
inline ContactState trial_stage(const ContactState& s,const Rate& k,double t){
    const double h=t-s.time_s;
    ContactState y=s;y.time_s=t;y.angle+=h*k.angle;y.omega+=h*k.omega;
    return y;
}
inline ContactState free_trial(const ContactModel& m,const ContactState& s,double end){
    const double h=end-s.time_s;
    if(!(h>0))throw std::runtime_error("Non-increasing free step");
    const auto k1=rate(m,s);
    const double mid=s.time_s+h/2;
    const auto k2=rate(m,trial_stage(s,k1,mid));
    const auto k3=rate(m,trial_stage(s,k2,mid));
    const auto k4=rate(m,trial_stage(s,k3,end));
    const auto combine=[&](double Rate::*p){return h/6*(k1.*p+2*(k2.*p)+2*(k3.*p)+k4.*p);};
    auto y=s;y.time_s=end;y.angle+=combine(&Rate::angle);y.omega+=combine(&Rate::omega);
    y.forward_ml+=combine(&Rate::fwd);y.reverse_ml+=combine(&Rate::rev);
    for(double x:{y.angle,y.omega,y.forward_ml,y.reverse_ml})checked(x);
    return y;
}
inline ContactState held_trial(const ContactModel& m,const ContactState& s,double end){
    const double h=end-s.time_s;
    if(h<0)throw std::runtime_error("Negative hold duration");
    auto y=s;y.time_s=end;
    const double q0=flow(m,s.time_s,s.angle,0),qm=flow(m,s.time_s+h/2,s.angle,0),
                 q1=flow(m,end,s.angle,0);
    y.forward_ml+=h/6*(std::max(q0,0.)+4*std::max(qm,0.)+std::max(q1,0.));
    y.reverse_ml+=h/6*(std::max(-q0,0.)+4*std::max(-qm,0.)+std::max(-q1,0.));
    checked(y.forward_ml);checked(y.reverse_ml);
    return y;
}
inline bool outside(const ContactModel& m,const ContactState& s,bool upper){
    return upper?(s.angle>m.upper||(s.angle==m.upper&&s.omega>0)):
        (s.angle<m.lower||(s.angle==m.lower&&s.omega<0));
}
inline bool inward(const ContactModel& m,const ContactState& s,double t){
    const double a=acceleration(m,t,s.angle,0);
    return s.mode==ContactMode::lower?a>0:a<0;
}
} // namespace contact_detail

inline ContactState initial_contact(const ContactModel& m,double t,double angle,double omega,
                                    const EventOptions& o={}){
    using namespace contact_detail;validate(m,o);
    ContactState s{t,angle,omega,0,0,ContactMode::free_motion};
    valid_state(m,s);
    if(omega==0&&angle==m.lower&&acceleration(m,t,angle,0)<=0)s.mode=ContactMode::lower;
    if(omega==0&&angle==m.upper&&acceleration(m,t,angle,0)>=0)s.mode=ContactMode::upper;
    return s;
}

// Inelastic impacts: locate time bracket BEFORE resetting velocity. Integrate
// flow up to the event, then at held contact until the inward force releases.
// Every accepted state is admissible. The caller's input is never modified.
inline ContactAdvance advance_contact(const ContactModel& m,const ContactState& previous,
                                       double end,const EventOptions& o={}){
    using namespace contact_detail;validate(m,o);valid_state(m,previous);
    if(!std::isfinite(end)||!(end>previous.time_s))throw std::invalid_argument("Invalid contact step time");
    ContactAdvance out;out.state=previous;
    auto& s=out.state;
    const auto add=[&](ValveEvent e){
        if(out.events.size()>=o.max_events)throw std::runtime_error("Excessive valve events");
        out.events.push_back(e);
    };
    const auto count=[&](){
        if(out.accepted_substeps>=o.max_substeps)throw std::runtime_error("Excessive valve substeps");
        ++out.accepted_substeps;
    };
    while(s.time_s<end){
        const double t0=s.time_s;
        const double t1=std::min(end,t0+o.max_step_s);
        if(!(t1>t0))throw std::runtime_error("Unrepresentable valve substep");
        if(s.mode!=ContactMode::free_motion){
            const auto kind=s.mode==ContactMode::upper?ValveEventKind::upper_release:ValveEventKind::lower_release;
            if(inward(m,s,t0)){
                add({kind,t0,t0,t0,s.angle,0,0});s.mode=ContactMode::free_motion;
                continue;
            }
            if(!inward(m,s,t1)){s=held_trial(m,s,t1);count();continue;}
            double lo=t0,hi=t1;
            while(hi-lo>o.root_tolerance_s){
                const double mid=lo+(hi-lo)/2;
                if(!(mid>lo&&mid<hi))break;
                if(inward(m,s,mid))hi=mid;else lo=mid;
            }
            s=held_trial(m,s,hi);count();
            add({kind,s.time_s,lo,hi,s.angle,0,0});
            s.mode=ContactMode::free_motion;continue;
        }
        auto y=free_trial(m,s,t1);
        const bool upper=outside(m,y,true);
        if(!upper&&!outside(m,y,false)){s=y;count();continue;}
        // Bracket first crossing in this scan interval; use free RK4 trials
        // from the same accepted state, not an interpolation of projected data.
        double lo=t0,hi=t1;
        while(hi-lo>o.root_tolerance_s){
            const double mid=lo+(hi-lo)/2;
            if(!(mid>lo&&mid<hi))break;
            if(outside(m,free_trial(m,s,mid),upper))hi=mid;else lo=mid;
        }
        y=free_trial(m,s,hi);
        const double w=y.omega;
        y.angle=upper?m.upper:m.lower;y.omega=0;
        y.mode=upper?ContactMode::upper:ContactMode::lower;
        add({upper?ValveEventKind::upper_impact:ValveEventKind::lower_impact,hi,lo,hi,y.angle,w,0});
        s=y;count();
    }
    valid_state(m,s);return out;
}

struct KSLeafletParameters {
    double cq=350,kp=5500,kf=50,kb=0,kv=0;
    double min_angle=0,max_angle=1.3089969389957472,reference_angle=1.3089969389957472;
};
// Same prescribed pressure torque and area ratio as the legacy KS leaflet.
// With nonzero minimum angle, reverse flow at seated contact is retained.
inline ContactModel make_ks_leaflet(KSLeafletParameters p,std::function<double(double)> dp){
    constexpr double half_pi=1.5707963267948966;
    for(double v:{p.cq,p.kp,p.kf,p.kb,p.kv,p.min_angle,p.max_angle,p.reference_angle})
        if(!std::isfinite(v)||v<0)throw std::invalid_argument("Invalid KS leaflet coefficients");
    if(!dp||p.cq<=0||p.kp<=0||p.max_angle<=p.min_angle||
       p.reference_angle<p.max_angle||p.reference_angle>half_pi||
       1-std::cos(p.reference_angle)<=0)throw std::invalid_argument("Invalid KS leaflet limits");
    auto q=[p,dp](double t,double theta,double){
        const double angle=std::clamp(theta,p.min_angle,p.max_angle),pressure=dp(t);
        const double ratio=(1-std::cos(angle))/(1-std::cos(p.reference_angle));
        return p.cq*ratio*ratio*std::copysign(std::sqrt(std::abs(pressure)),pressure);
    };
    return {p.min_angle,p.max_angle,[p,dp,q](double t,double theta,double w){
        const double f=q(t,theta,w);
        return (p.kp*dp(t)+p.kb*f)*std::cos(theta)-p.kf*w-p.kv*std::max(0.,f)*std::sin(2*theta);
    },q};
}
} // namespace eon::cardio::experimental
