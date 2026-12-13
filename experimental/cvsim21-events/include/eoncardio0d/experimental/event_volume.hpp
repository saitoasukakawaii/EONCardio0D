#pragma once
#include <eoncardio0d/experimental/event_graph.hpp>

namespace eon::cardio::experimental::cvsim21 {

struct EventControls {
    double relative=2e-5,volume_atol=1e-6,pressure_atol=1e-5;
    double control_dt=1./256,max_dt=.02,min_dt=1e-9;
    std::size_t attempt_budget=4000000;
};
struct EventStats {
    std::size_t accepted=0,rejected=0,newton_failures=0,newton_iterations=0,
        switches=0,control_updates=0,atrial_events=0,ventricular_events=0;
    double min_dt=std::numeric_limits<double>::infinity(),max_dt=0,max_defect=0,
        mass_error=0,local_error=0,latch_pressure_jump=0,latch_volume_jump=0,remap_error=0;
};
struct HeartEvent {
    double time,rr,phase,ta,tv,pr,last_a,last_v;
    bool atrium,ventricle;
    std::array<double,2> latched;
    double pressure_jump;
};
class EventVolumeModel {
    EventGraph graph_;
    EventClock clock_;
    HeldtReflex reflex_;
    Effects effects_;
    EventControls controls_;
    V21 v_{};
    Q24 integral_{};
    double inventory_=0,loss0_=0,proposed_,next_control_;
    std::size_t tick_=1,attempts_=0;
    bool feedback_;
    EventStats stats_;
    std::vector<HeartEvent> events_;
    struct Trial {
        V21 v{};
        Q24 flux{};
        EventGraph::Sample first,last;
        double local=0;
        unsigned iterations=0;
    };
    static double sum(const V21& v){return std::accumulate(v.begin(),v.end(),0.);}
    Trial trapezoid(const V21& v,double t,double end)const{
        using namespace implicit_detail;
        const double h=end-t;
        const auto c0=clock_.compliance(t),c1=clock_.compliance(end);
        const auto f0=graph_.evaluate(v,c0,effects_,t);
        const double lost=graph_.forcing(end).loss-f0.forcing.loss;
        const auto unpack=[&](const Vector& z){
            V21 x=v;for(std::size_t i=0;i<21;++i)x[i]+=z[i];return x;
        };
        const auto f=[&](const Vector& z){
            const auto b=graph_.evaluate(unpack(z),c1,effects_,end);
            Vector r(21);
            for(std::size_t i=0;i<21;++i)
                r[i]=z[i]-.5*h*(f0.rate[i]+b.rate[i])+lost*EventGraph::loss_fraction[i];
            return r;
        };
        Derivative jac=[&](const Vector& z){
            Matrix j;(void)graph_.evaluate(unpack(z),c1,effects_,end,&j);
            for(std::size_t i=0;i<21;++i)for(std::size_t k=0;k<21;++k)
                j[i][k]=(i==k?1.:0.)-.5*h*j[i][k];
            return j;
        };
        // Rate increments, not absolute volume unknowns, avoid residual
        // cancellation when a short step meets an exact event boundary.
        NewtonOptions o;o.scaled_residual_tolerance=2e-13;
        auto z=newton(Vector(21,0.),f,jac,o);
        Trial a;a.v=unpack(z.value);a.first=f0;
        a.last=graph_.evaluate(a.v,c1,effects_,end);a.iterations=z.iterations;
        V21 audit{};
        for(std::size_t j=0;j<24;++j){
            a.flux[j]=.5*h*(a.first.q[j]+a.last.q[j]);
            const auto& b=EventGraph::edges[j];audit[b.a]-=a.flux[j];audit[b.b]+=a.flux[j];
        }
        for(std::size_t i=0;i<21;++i)
            a.local=std::max(a.local,std::abs(a.v[i]-v[i]-audit[i]+lost*EventGraph::loss_fraction[i]));
        if(a.local>1e-9)throw SolveFailure("Local transport mismatch");
        return a;
    }
    double defect(const Trial& full,const Trial& left,const Trial& right,bool nonsmooth)const{
        double e=0;const double div=nonsmooth?1.:3.;
        for(std::size_t i=0;i<21;++i){
            const double vscale=controls_.volume_atol+controls_.relative*
                std::max({std::abs(v_[i]),std::abs(full.v[i]),std::abs(right.v[i])});
            const double pscale=controls_.pressure_atol+controls_.relative*
                std::max({std::abs(left.first.p[i]),std::abs(full.last.p[i]),std::abs(right.last.p[i])});
            e=std::max({e,std::abs(full.v[i]-right.v[i])/(div*vscale),
                std::abs(full.last.p[i]-right.last.p[i])/(div*pscale)});
        }
        return e;
    }
public:
    EventVolumeModel(Parameters p,V21 x,TiltSchedule tilt,bool feedback,EventControls control={})
        :graph_(p,tilt),clock_(p),reflex_(p),effects_(Effects::initial(p)),controls_(control),
         proposed_(std::min(control.max_dt,control.control_dt)),next_control_(control.control_dt),feedback_(feedback){
        if(!finite(std::array<double,5>{control.relative,control.volume_atol,control.pressure_atol,control.control_dt,control.max_dt})||
           !(control.relative>0&&control.volume_atol>0&&control.pressure_atol>0&&control.control_dt>0&&
             control.control_dt<=.0625&&control.min_dt>0&&control.max_dt>=control.min_dt&&control.attempt_budget))
            throw std::invalid_argument("Invalid event integrator controls");
        v_=graph_.from_pressure(x,clock_.compliance(0),effects_,0);
        loss0_=graph_.forcing(0).loss;inventory_=sum(v_);
        (void)fields();
    }
    const EventClock& clock()const{return clock_;}
    const V21& volume()const{return v_;}
    const Effects& effects()const{return effects_;}
    const Q24& transport()const{return integral_;}
    const EventStats& stats()const{return stats_;}
    const std::vector<HeartEvent>& events()const{return events_;}
    double time()const{return clock_.time();}
    double loss()const{return graph_.forcing(time()).loss-loss0_;}
    double initial_volume()const{return inventory_;}
    EventGraph::Sample fields()const{return graph_.evaluate(v_,clock_.compliance(time()),effects_,time());}
    void advance(double target){
        if(!std::isfinite(target)||!(target>time()))throw std::invalid_argument("Nonincreasing requested sample");
        constexpr double eps=2e-12;
        while(time()<target){
            if(++attempts_>controls_.attempt_budget)throw SolveFailure("Attempt budget");
            const double t=time(),bound=std::min({target,next_control_,clock_.next_boundary(effects_.hr),graph_.next_tilt_boundary(t)});
            const double end=bound-t<=proposed_+eps?bound:t+proposed_,h=end-t;
            if(!(h>0))throw SolveFailure("Unrepresentable event interval");
            Trial full,left,right;double error=0;bool nonsmooth=false;
            try{
                const double mid=t+h/2;
                if(!(mid>t&&end>mid))throw SolveFailure("Unrepresentable half step");
                full=trapezoid(v_,t,end);left=trapezoid(v_,t,mid);right=trapezoid(left.v,mid,end);
                nonsmooth=left.first.active!=left.last.active||left.last.active!=right.last.active||
                    full.last.active!=right.last.active;
                error=defect(full,left,right,nonsmooth);
            }catch(const SolveFailure&){
                ++stats_.newton_failures;++stats_.rejected;
                if(h*.5<controls_.min_dt)throw;
                proposed_=h*.5;continue;
            }
            if(!(std::isfinite(error)&&error<=1)){
                ++stats_.rejected;
                if(h*.5<controls_.min_dt)throw SolveFailure("Local defect exceeds minimum step");
                proposed_=h*(std::isfinite(error)?std::clamp(.8*std::pow(error,nonsmooth?-.5:-1./3),.2,.5):.5);
                continue;
            }
            // Commit only after all endpoint event/feedback and conservation
            // audits succeed. Feedback samples are fixed in physical time;
            // rejected trials and intermediate half steps never enter history.
            auto next=clock_;
            const auto event=next.accept(end,effects_.hr,effects_.compliance);
            const auto post=graph_.evaluate(right.v,next.compliance(end),effects_,end);
            double jump=0;
            if(event.atrium||event.ventricle){
                for(std::size_t i=0;i<21;++i)jump=std::max(jump,std::abs(post.p[i]-right.last.p[i]));
                if(jump>1e-7)throw SolveFailure("Noncontinuous pressure at relaxed cardiac reset");
            }
            const double mass=std::abs(sum(right.v)+graph_.forcing(end).loss-loss0_-inventory_);
            if(mass>1e-7)throw SolveFailure("Global volume ledger");
            const bool tick=std::abs(end-next_control_)<=eps;
            Effects effect=effects_;double remap=0;
            std::optional<HeldtReflex> pending;
            if(tick){
                HeldtReflex::Input in{next_control_,controls_.control_dt,post.p[0],post.p[15],
                    post.forcing.thoracic,post.forcing.carotid,{post.p[3],post.p[8],post.p[10],post.p[12]},
                    {0,0},feedback_,feedback_};
                pending=reflex_;const auto e=pending->advance(in);
                effect={e.hr,e.compliance,e.resistance,e.unstressed};
                const auto f=graph_.evaluate(right.v,next.compliance(end),effect,end);
                const std::array<std::size_t,4> veins{3,8,10,12};
                for(std::size_t i=0;i<4;++i)remap=std::max(remap,std::abs(f.p[veins[i]]-e.pressure[i]));
                if(remap>1e-8)throw SolveFailure("Venous remapping mismatch");
            }
            v_=right.v;clock_=next;effects_=effect;
            for(std::size_t i=0;i<24;++i)integral_[i]+=left.flux[i]+right.flux[i];
            if(tick){reflex_=std::move(*pending);++tick_;next_control_=static_cast<double>(tick_)*controls_.control_dt;++stats_.control_updates;}
            if(event.atrium||event.ventricle){
                events_.push_back({end,event.rr,event.phase,clock_.ta(),clock_.tv(),clock_.pr(),
                    clock_.last_a(),clock_.last_v(),event.atrium,event.ventricle,clock_.latched(),jump});
                if(event.atrium)++stats_.atrial_events;
                if(event.ventricle)++stats_.ventricular_events;
                stats_.latch_pressure_jump=std::max(stats_.latch_pressure_jump,jump);
                // V is a conserved differential coordinate. Neither reset
                // modifies it. Record the actual before/after state identity.
                for(std::size_t i=0;i<21;++i)stats_.latch_volume_jump=std::max(stats_.latch_volume_jump,std::abs(v_[i]-right.v[i]));
            }
            ++stats_.accepted;if(nonsmooth)++stats_.switches;
            stats_.newton_iterations+=full.iterations+left.iterations+right.iterations;
            stats_.min_dt=std::min(stats_.min_dt,h);stats_.max_dt=std::max(stats_.max_dt,h);
            stats_.max_defect=std::max(stats_.max_defect,error);stats_.mass_error=std::max(stats_.mass_error,mass);
            stats_.local_error=std::max({stats_.local_error,left.local,right.local});
            stats_.remap_error=std::max(stats_.remap_error,remap);
            const double factor=error>0?std::clamp(.9*std::pow(error,nonsmooth?-.5:-1./3),.5,2.):2.;
            // An output/event boundary can truncate a successful step; do
            // not force every subsequent step to inherit the tiny remainder.
            const double grown=h*factor;
            proposed_=std::clamp(error<.05?std::max(grown,proposed_):grown,controls_.min_dt,controls_.max_dt);
        }
    }
};
} // namespace eon::cardio::experimental::cvsim21
