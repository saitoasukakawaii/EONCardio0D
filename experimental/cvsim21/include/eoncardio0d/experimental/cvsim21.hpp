#pragma once
#include <eoncardio0d/experimental/heldt_reflex.hpp>
#include <array>
#include <cstddef>
#include <limits>
#include <utility>

namespace eon::cardio::experimental::cvsim21 {
using Parameters=HeldtReflex::Parameters;
using V21=std::array<double,21>;
using Q24=std::array<double,24>;
constexpr double pi=3.14159265358979323846;
template<std::size_t N> bool finite(const std::array<double,N>& x){
    return std::all_of(x.begin(),x.end(),[](double v){return std::isfinite(v);});
}

// Discrete source-compatible IPFM clock. Retain the original sample-count
// convention and pending PR/systolic intervals. This is not a claim that
// sample-count averaging equals an exact continuous integral for variable dt.
struct Clock {
    double a=0,v=0,old_a=0,next_v=0,pr=0,ta=0,tv=0;
    double pending_pr=0,pending_ta=0,pending_tv=0,sum_hr=0;
    std::size_t count=1,beats=0;
    std::array<double,2> latched{};
    static Clock initial(const Parameters& p){
        Clock c;const double root=std::sqrt(60/p[90]);
        c.pr=c.pending_pr=p[118]*root;c.ta=c.pending_ta=p[119]*root;
        c.tv=c.pending_tv=p[120]*root;c.v=c.next_v=-c.pr;
        c.sum_hr=p[90];c.latched={p[46],p[52]};return c;
    }
    Clock advance(const Parameters& p,double h,double hr,const std::array<double,2>& effect)const{
        if(!(h>0&&std::isfinite(h)&&hr>0&&std::isfinite(hr)&&effect[0]>0&&effect[1]>0))
            throw std::invalid_argument("Invalid clock step");
        Clock c=*this;
        const double n=static_cast<double>(count),f0=sum_hr*a/n,
            f1=(sum_hr+hr)*(a+h)/(n+1);
        const double previous_pending_pr=pending_pr;
        double rr=0;
        if(f1>=60){
            rr=f0<=60&&f1!=f0?a+h*(60-f0)/(f1-f0):a+h;
            if(!(rr>0&&std::isfinite(rr)))throw std::runtime_error("Invalid clock onset");
            const double s=std::sqrt(rr);
            c.pending_pr=p[118]*s;c.pending_ta=p[119]*s;c.pending_tv=p[120]*s;
        }
        if(f1>=60&&a-pr>1.5*tv){
            c.a=rr-a;c.old_a=rr-c.a;
            c.v=c.next_v=c.a-previous_pending_pr;
            c.pr=c.pending_pr;c.ta=c.pending_ta;c.tv=c.pending_tv;c.latched=effect;
            c.sum_hr=60/rr;c.count=1;++c.beats;
        }else if(f1>=60&&a-pr+previous_pending_pr>1.5*tv){
            c.a=rr-a;c.next_v=c.a-previous_pending_pr;c.old_a+=h;c.v+=h;
            c.ta=c.pending_ta;c.sum_hr=60/rr;c.count=1;++c.beats;
        }else{
            c.old_a+=h;c.a+=h;c.next_v+=h;
            if(c.old_a-pr>1.5*tv){
                c.v=c.next_v;c.pr=c.pending_pr;c.tv=c.pending_tv;
                c.latched=effect;c.old_a=c.a;
            }else c.v+=h;
            c.sum_hr+=hr;++c.count;
        }
        return c;
    }
    // The pinned C RK4 takes a full endpoint clock trial from its midpoint
    // timing parameters, but restores four ages and the cumulative HR/count
    // to the original state. Preserve this choice for fixed-grid comparisons.
    Clock endpoint(const Clock& mid,const Parameters& p,double h,double hr,
                   const std::array<double,2>& effect)const{
        Clock c=mid;
        c.a=a;c.v=v;c.old_a=old_a;c.next_v=next_v;c.sum_hr=sum_hr;
        c.count=count;c.beats=beats;
        return c.advance(p,h,hr,effect);
    }
    std::array<double,4> compliance(const Parameters& p)const{
        const auto pulse=[](double age,double duration,bool vent){
            if(vent&&age<=0)return 0.;
            if(age<=duration)return .5*(1-std::cos(pi*age/duration));
            if(age<=1.5*duration)return .5*(1+std::cos(2*pi*(age-duration)/duration));
            return 0.;
        };
        const double aa=pulse(a,ta,false),av=pulse(v,tv,true);
        const auto C=[](double cd,double cs,double x){return 1/(1/cd+(1/cs-1/cd)*x);};
        return {C(p[43],p[44],aa),C(p[45],latched[0],av),
            C(p[49],p[50],aa),C(p[51],latched[1],av)};
    }
};

struct TiltSchedule {
    double start=10,ramp=4,hold=30,angle_deg=60;
    bool enabled=false;
};
struct Stress {
    double angle_deg=0,thoracic=0,carotid=0,leak=0,loss=0;
    std::array<double,15> grav{};
};
// Up/hold exactly follow the released forcing equations. Return uses a
// continuous elapsed-time convention, explicitly distinguished from the
// released return branch. Fluid exchange is a first-order filter of the
// signed rectangular tilt drive; its analytic integral is audited.
inline Stress stress(const Parameters& p,const TiltSchedule& s,double t){
    Stress z;z.thoracic=p[31];
    if(!s.enabled||t<s.start)return z;
    constexpr double tau=276;
    const double a=s.angle_deg*pi/180,u=t-s.start;
    const double q=p[74]/s.ramp*std::sin(a)/std::sin(85*pi/180);
    const double raised=-std::expm1(-s.ramp/tau);
    const double qhold=q*raised*std::exp(-s.hold/tau);
    const double lhold=q*s.ramp-tau*qhold;
    double angle=0;
    if(u<=s.ramp){
        angle=a*.5*(1-std::cos(pi*u/s.ramp));
        z.leak=q*(-std::expm1(-u/tau));z.loss=q*u-tau*z.leak;
    }else if(u<=s.ramp+s.hold){
        angle=a;
        z.leak=q*raised*std::exp(-(u-s.ramp)/tau);
        z.loss=q*s.ramp-tau*z.leak;
    }else if(u<=2*s.ramp+s.hold){
        const double v=u-s.ramp-s.hold;
        angle=a*.5*(1+std::cos(pi*v/s.ramp));
        z.leak=(qhold+q)*std::exp(-v/tau)-q;
        z.loss=lhold-q*v+tau*(qhold+q)*(-std::expm1(-v/tau));
    }else{
        const double v=u-2*s.ramp-s.hold;
        const double lend=lhold-q*s.ramp+tau*(qhold+q)*raised;
        z.loss=lend*std::exp(-v/tau);z.leak=-z.loss/tau;
    }
    const double g=.738*std::sin(angle);
    z.angle_deg=angle*180/pi;z.thoracic=p[31]-3.5/.738*std::sin(a)*g;
    z.carotid=p[14]*g;
    for(std::size_t i=0;i<15;++i){
        const double div=(i==6||i==11||i==12||i==13)?3.:2.;
        z.grav[i]=p[121+i]/div*g;
    }
    return z;
}
struct Effects {
    double hr=0;
    std::array<double,2> compliance{};
    HeldtReflex::Four resistance{},v0{};
    static Effects initial(const Parameters& p){
        return {p[90],{p[46],p[52]},{p[53],p[55],p[57],p[59]},
            {p[77],p[78],p[79],p[80]}};
    }
};
struct Fields {
    V21 pressure{},rate{};
    Q24 flow{};
    Stress forcing{};
};
struct Step {
    V21 volume{};
    Q24 transport{};
    double leakage=0;
};
class Model {
    friend class SourcePressureModel; // audit-only pressure formulation; no volume path change
    Parameters p_;
    TiltSchedule tilt_;
    HeldtReflex feedback_;
    Clock clock_;
    Effects effects_;
    V21 volume_{};
    double t_=0,lost_=0,initial_=0,local_error_=0,mass_error_=0,remap_error_=0;
    std::array<double,24> integral_{};
    bool arterial_,cardiopulmonary_;
    // Model graph expressed as incidence, not copied pressure derivative rows.
    struct Edge {std::size_t a,b,r;int gravity,sgn,control,kind;};
    static constexpr std::array<Edge,24> edges{{
        {20,0,69,0,-1,-1,1},{0,1,105,1,-1,-1,0},
        {1,2,106,2,-1,-1,0},{2,3,53,-1,0,0,0},
        {3,4,54,3,1,-1,2},{4,15,63,4,1,-1,0},
        {0,5,107,5,1,-1,0},{5,6,108,6,1,-1,0},
        {6,7,109,7,1,-1,0},{7,8,55,-1,0,1,0},
        {8,13,56,8,-1,-1,0},{6,9,110,9,1,-1,0},
        {9,10,57,-1,0,2,0},{10,13,58,10,-1,-1,0},
        {6,11,111,11,1,-1,0},{11,12,59,-1,0,3,0},
        {12,13,60,12,-1,-1,1},{13,14,61,13,-1,-1,0},
        {14,15,62,14,-1,-1,0},{15,16,64,-1,0,-1,1},
        {16,17,65,-1,0,-1,1},{17,18,66,-1,0,-1,0},
        {18,19,67,-1,0,-1,0},{19,20,68,-1,0,-1,1}
    }};
    static constexpr std::array<std::size_t,21> ci{
        97,98,100,36,42,99,101,102,37,103,38,104,39,40,41,43,45,47,48,49,51};
    static constexpr std::array<std::size_t,21> zi{
        136,137,139,77,83,138,140,141,78,142,79,143,80,81,82,84,85,86,87,88,89};
    static constexpr std::array<int,21> thorax{1,1,0,0,1,1,0,0,0,0,0,0,0,0,1,1,1,1,1,1,1};
    static int nonlinear(std::size_t i){return i==10?71:i==12?72:i==13?73:-1;}
    double zero(std::size_t i,const Effects& e)const{
        if(i==3)return e.v0[0];
        if(i==8)return e.v0[1];
        if(i==10)return e.v0[2];
        if(i==12)return e.v0[3];
        return p_[zi[i]];
    }
    double compliance(std::size_t i,const std::array<double,4>& heart)const{
        if(i==15)return heart[0];
        if(i==16)return heart[1];
        if(i==19)return heart[2];
        if(i==20)return heart[3];
        return p_[ci[i]];
    }
    V21 from_pressure(const V21& pressure,const Clock& c,const Effects& e,const Stress& st)const{
        V21 result{};const auto heart=c.compliance(p_);
        for(std::size_t i=0;i<21;++i){
            const double dp=pressure[i]-(thorax[i]?st.thoracic:0.),cap=compliance(i,heart);
            const int k=nonlinear(i);
            double stressed=cap*dp;
            if(k>=0){
                const double vmax=p_[static_cast<std::size_t>(k)];
                stressed=2*vmax/pi*std::atan(pi*cap*dp/(2*vmax));
            }
            result[i]=zero(i,e)+stressed;
        }
        return result;
    }
    Fields evaluate(const V21& volume,const Clock& c,const Effects& e,double t)const{
        Fields f;f.forcing=stress(p_,tilt_,t);
        const auto heart=c.compliance(p_);
        for(std::size_t i=0;i<21;++i){
            const double v=volume[i]-zero(i,e),cap=compliance(i,heart);
            const int k=nonlinear(i);
            if(!(std::isfinite(volume[i])&&volume[i]>0&&cap>0))throw std::runtime_error("Invalid CVSim storage");
            double dp=v/cap;
            if(k>=0){
                const double vmax=p_[static_cast<std::size_t>(k)];
                if(!(std::abs(v)<vmax))throw std::runtime_error("Nonlinear vein outside storage domain");
                dp=2*vmax/(pi*cap)*std::tan(pi*v/(2*vmax));
            }
            f.pressure[i]=dp+(thorax[i]?f.forcing.thoracic:0.);
        }
        for(std::size_t j=0;j<edges.size();++j){
            const auto& b=edges[j];
            const double gravity=b.gravity>=0?f.forcing.grav[static_cast<std::size_t>(b.gravity)]*b.sgn:0.;
            const double r=b.control>=0?e.resistance[static_cast<std::size_t>(b.control)]:p_[b.r];
            double drive=f.pressure[b.a]-f.pressure[b.b]+gravity;
            if(b.kind==2)drive=f.pressure[b.a]+gravity-std::max(f.pressure[b.b],f.forcing.thoracic);
            if(b.kind!=0)drive=std::max(0.,drive);
            f.flow[j]=drive/r;f.rate[b.a]-=f.flow[j];f.rate[b.b]+=f.flow[j];
        }
        f.rate[10]-=7./63*f.forcing.leak;
        f.rate[12]-=40./63*f.forcing.leak;
        f.rate[13]-=16./63*f.forcing.leak;
        if(!finite(f.pressure)||!finite(f.flow)||!finite(f.rate))throw std::runtime_error("Nonfinite CVSim state");
        return f;
    }
    static V21 plus(const V21& a,const V21& b,double h){
        V21 out=a;for(std::size_t i=0;i<21;++i)out[i]+=h*b[i];return out;
    }
public:
    Model(Parameters p,V21 initial_pressure,TiltSchedule tilt,bool arterial,bool cardiopulmonary)
        :p_(p),tilt_(tilt),feedback_(p),clock_(Clock::initial(p)),effects_(Effects::initial(p)),
         arterial_(arterial),cardiopulmonary_(cardiopulmonary){
        if(!finite(p)||!finite(initial_pressure)||!(tilt.start>=0&&tilt.ramp>0&&tilt.hold>=0&&
           tilt.angle_deg>=0&&tilt.angle_deg<=90))throw std::invalid_argument("Invalid CVSim parameters");
        for(auto i:ci)if(!(p_[i]>0))throw std::invalid_argument("Invalid compliance");
        for(auto i:{44,46,50,52,71,72,73,118,119,120})if(!(p_[static_cast<std::size_t>(i)]>0))
            throw std::invalid_argument("Invalid heart or vein scale");
        for(const auto& e:edges)if(!(p_[e.r]>0))throw std::invalid_argument("Invalid resistance");
        volume_=from_pressure(initial_pressure,clock_,effects_,stress(p_,tilt_,0));
        initial_=std::accumulate(volume_.begin(),volume_.end(),0.);
        (void)fields();
    }
    double time()const{return t_;}
    const Clock& clock()const{return clock_;}
    const Effects& effects()const{return effects_;}
    const V21& volume()const{return volume_;}
    const Q24& transport()const{return integral_;}
    double loss()const{return lost_;}
    double initial_volume()const{return initial_;}
    double mass_error()const{return mass_error_;}
    double local_error()const{return local_error_;}
    double remap_error()const{return remap_error_;}
    Fields fields()const{return evaluate(volume_,clock_,effects_,t_);}
    void advance(double h){
        if(!(h>0&&h<=.001&&std::isfinite(h)))throw std::invalid_argument("Use resolved fixed step <= 1 ms");
        const auto k1=fields();
        const auto mid=clock_.advance(p_,h/2,effects_.hr,effects_.compliance);
        const auto end=clock_.endpoint(mid,p_,h,effects_.hr,effects_.compliance);
        const auto k2=evaluate(plus(volume_,k1.rate,h/2),mid,effects_,t_+h/2);
        const auto k3=evaluate(plus(volume_,k2.rate,h/2),mid,effects_,t_+h/2);
        const auto k4=evaluate(plus(volume_,k3.rate,h),end,effects_,t_+h);
        Step step;
        const auto integrate=[&](double a,double b,double c,double d){return h/6*(a+2*b+2*c+d);};
        for(std::size_t i=0;i<21;++i)step.volume[i]=volume_[i]+integrate(k1.rate[i],k2.rate[i],k3.rate[i],k4.rate[i]);
        for(std::size_t j=0;j<24;++j)step.transport[j]=integrate(k1.flow[j],k2.flow[j],k3.flow[j],k4.flow[j]);
        step.leakage=integrate(k1.forcing.leak,k2.forcing.leak,k3.forcing.leak,k4.forcing.leak);
        V21 audit{};
        for(std::size_t j=0;j<24;++j){audit[edges[j].a]-=step.transport[j];audit[edges[j].b]+=step.transport[j];}
        audit[10]-=7./63*step.leakage;audit[12]-=40./63*step.leakage;audit[13]-=16./63*step.leakage;
        double local=0;
        for(std::size_t i=0;i<21;++i)local=std::max(local,std::abs(step.volume[i]-volume_[i]-audit[i]));
        const auto before=evaluate(step.volume,end,effects_,t_+h);
        HeldtReflex::Input input{t_+h,h,before.pressure[0],before.pressure[15],
            before.forcing.thoracic,before.forcing.carotid,
            {before.pressure[3],before.pressure[8],before.pressure[10],before.pressure[12]},
            {0,0},arterial_,cardiopulmonary_};
        auto candidate=feedback_;
        const auto e=candidate.advance(input);
        const Effects updated{e.hr,e.compliance,e.resistance,e.unstressed};
        const auto after=evaluate(step.volume,end,updated,t_+h);
        const std::array<std::size_t,4> veins{3,8,10,12};
        double remap=0;
        for(std::size_t i=0;i<4;++i)remap=std::max(remap,std::abs(after.pressure[veins[i]]-e.pressure[i]));
        const double mass=std::abs(std::accumulate(step.volume.begin(),step.volume.end(),0.)+lost_+step.leakage-initial_);
        if(local>1e-9||mass>1e-7||remap>1e-8)throw std::runtime_error("CVSim conservation audit failed");
        volume_=step.volume;clock_=end;effects_=updated;feedback_=std::move(candidate);
        t_+=h;lost_+=step.leakage;
        for(std::size_t j=0;j<24;++j)integral_[j]+=step.transport[j];
        local_error_=std::max(local_error_,local);mass_error_=std::max(mass_error_,mass);
        remap_error_=std::max(remap_error_,remap);
    }
};
} // namespace eon::cardio::experimental::cvsim21
