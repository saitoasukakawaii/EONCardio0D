#pragma once
#include <eoncardio0d/experimental/hybrid_network.hpp>

namespace eon::cardio::experimental {

// A numerical sensitivity of the event-resolved discrete trajectory, NOT
// a derivative through a change of event topology. The evaluator must
// independently initialize the same model and use the requested max step
// and root tolerance on each trial.
using EventTrace=std::vector<HybridNetwork::Event>;
using EventEvaluator=std::function<EventTrace(double parameter,double max_dt,double root_tol)>;
enum class EventSensitivityStatus {qualified, no_events, changed_sequence, unresolved_event, inconsistent_refinement};
inline const char* to_string(EventSensitivityStatus s){
    switch(s){
    case EventSensitivityStatus::qualified:return "qualified";
    case EventSensitivityStatus::no_events:return "no_events";
    case EventSensitivityStatus::changed_sequence:return "changed_sequence";
    case EventSensitivityStatus::unresolved_event:return "unresolved_event";
    case EventSensitivityStatus::inconsistent_refinement:return "inconsistent_refinement";
    }
    return "unknown";
}
struct EventSensitivityControls {
    double parameter=1.,delta=.01,max_dt=.001,root_tol=1e-10;
    double derivative_relative=.03,derivative_absolute=1e-8;
    double impact_speed_min=1e-6,min_separation_s=1e-7;
};
struct EventDerivative {
    std::string branch,kind;
    double time_s=0.,derivative_s_per_unit=0.,coarse_derivative=0.,wide_derivative=0.;
    double bracket_uncertainty=0.,step_defect=0.,parameter_defect=0.;
};
struct EventSensitivityResult {
    EventSensitivityStatus status=EventSensitivityStatus::no_events;
    std::string detail;
    std::size_t evaluations=0;
    std::vector<EventDerivative> derivatives;
};
namespace event_sensitivity_detail {
inline bool same_sequence(const EventTrace& a,const EventTrace& b){
    if(a.size()!=b.size())return false;
    for(std::size_t i=0;i<a.size();++i)
        if(a[i].branch!=b[i].branch||a[i].kind!=b[i].kind)return false;
    return true;
}
inline bool resolved(const EventTrace& events,const EventSensitivityControls& c){
    for(std::size_t i=0;i<events.size();++i){
        const auto& e=events[i];
        // Immediate algebraic releases and simultaneous events require
        // separate reset/schedule differentiation. Fail closed here.
        if(e.branch.empty()||!implicit_detail::finite({e.t,e.lo,e.hi,e.before,e.after})||
           e.lo<0||e.lo>e.t||e.t>e.hi||e.hi<=e.lo||
           e.hi-e.lo>c.root_tol*(1.+1e-5))return false;
        if(i&&e.lo-events[i-1].hi<c.min_separation_s)return false;
        if(e.kind=="upper_impact"){
            if(e.before<c.impact_speed_min||std::abs(e.after)>1e-7)return false;
        }else if(e.kind=="lower_impact"){
            if(e.before> -c.impact_speed_min||std::abs(e.after)>1e-7)return false;
        }else if(e.kind!="lower_release"&&e.kind!="upper_release")return false;
    }
    return true;
}
inline double uncertainty(const HybridNetwork::Event& a,const HybridNetwork::Event& b,double delta){
    // Each true root lies in its own bracket. The centered difference
    // of reported times is uncertain by at most this sum of widths.
    return ((a.hi-a.lo)+(b.hi-b.lo))/(2*delta);
}
}
inline EventSensitivityResult event_time_sensitivity(const EventEvaluator& evaluate,const EventSensitivityControls& c){
    using namespace event_sensitivity_detail;
    if(!evaluate||!implicit_detail::finite({c.parameter,c.delta,c.max_dt,c.root_tol,c.derivative_relative,
         c.derivative_absolute,c.impact_speed_min,c.min_separation_s})||
       !(c.delta>0&&c.max_dt>0&&c.root_tol>0&&c.root_tol<c.max_dt/100&&
         c.derivative_relative>0&&c.derivative_relative<1&&c.derivative_absolute>0&&
         c.impact_speed_min>0&&c.min_separation_s>=c.root_tol&&
         std::isfinite(c.parameter+c.delta)&&std::isfinite(c.parameter-c.delta)&&
         c.parameter+c.delta/2>c.parameter&&c.parameter-c.delta/2<c.parameter))
        throw std::invalid_argument("Invalid event sensitivity controls");
    EventSensitivityResult out;
    const auto run=[&](double p,double h){++out.evaluations;return evaluate(p,h,c.root_tol);};
    const double p=c.parameter,d=c.delta,h=c.max_dt;
    const auto base=run(p,h/2);
    if(base.empty()){
        out.status=EventSensitivityStatus::no_events;out.detail="No baseline events";return out;
    }
    const auto coarse=run(p,h),cm=run(p-d/2,h),cp=run(p+d/2,h);
    const auto fm=run(p-d/2,h/2),fp=run(p+d/2,h/2);
    const auto wm=run(p-d,h/2),wp=run(p+d,h/2);
    for(const auto* trace:{&base,&coarse,&cm,&cp,&fm,&fp,&wm,&wp}){
        if(!same_sequence(base,*trace)){
            out.status=EventSensitivityStatus::changed_sequence;out.detail="Event count, order or identity differs";return out;
        }
        if(!resolved(*trace,c)){
            out.status=EventSensitivityStatus::unresolved_event;out.detail="Unresolved, immediate, coincident or grazing event";return out;
        }
    }
    std::vector<EventDerivative> result;
    for(std::size_t i=0;i<base.size();++i){
        const double fine=(fp[i].t-fm[i].t)/d;
        const double old=(cp[i].t-cm[i].t)/d;
        const double wide=(wp[i].t-wm[i].t)/(2*d);
        const double bracket=uncertainty(fp[i],fm[i],d/2);
        const double step=std::abs(fine-old),param=std::abs(fine-wide);
        const double limit=c.derivative_absolute+c.derivative_relative*std::max({std::abs(fine),std::abs(old),std::abs(wide)});
        if(!implicit_detail::finite({fine,old,wide,bracket,step,param,limit})||
           bracket+uncertainty(cp[i],cm[i],d/2)+step>limit||
           bracket+uncertainty(wp[i],wm[i],d)+param>limit){
            out.status=EventSensitivityStatus::inconsistent_refinement;
            out.detail="Root bracket or refinement uncertainty exceeds derivative tolerance";return out;
        }
        result.push_back({base[i].branch,base[i].kind,base[i].t,fine,old,wide,bracket,step,param});
    }
    out.status=EventSensitivityStatus::qualified;
    out.detail="Matched event sequence and two parameter/time refinements";
    out.derivatives=std::move(result);return out;
}

// Standalone physical-time driver. The grid and tolerance are independent
// of the perturbed parameter. Preserve accepted volume and mode history.
inline EventTrace hybrid_event_trace(const Config& cfg,double end,double max_dt,double root_tol){
    if(!implicit_detail::finite({end,max_dt,root_tol})||!(end>0&&end<=120&&max_dt>0&&root_tol>0)||
       end/max_dt>2000000)throw std::invalid_argument("Invalid event trace window");
    HybridNetwork net(cfg);auto state=net.initial();
    const double inv=net.invariant(state);
    EventTrace trace;
    const auto steps=static_cast<std::size_t>(std::ceil(end/max_dt));
    for(std::size_t i=1;i<=steps;++i){
        const auto next=net.advance(state,end*static_cast<double>(i)/static_cast<double>(steps),root_tol);
        if(std::abs(net.invariant(next.state)-inv)>1e-7)throw SolveFailure("Event trace conservation");
        trace.insert(trace.end(),next.events.begin(),next.events.end());
        state=next.state;
    }
    return trace;
}
}
