#include <eoncardio0d/experimental/event_sensitivity.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
// Independent energy integral: theta''=Kp*dp*cos(theta),
// theta(0)=theta'(0)=0. Substitute theta=u^2 at the lower endpoint.
double exact_hit(double kp,double dp,double stop){
    const unsigned N=8192;
    const double umax=std::sqrt(stop),du=umax/static_cast<double>(N);
    const auto f=[&](double u){
        return u==0.?2/std::sqrt(2*kp*dp):2*u/std::sqrt(2*kp*dp*std::sin(u*u));};
    double v=f(0)+f(umax);
    for(unsigned i=1;i<N;++i)v+=(i%2?4.:2.)*f(static_cast<double>(i)*du);
    return v*du/3;
}
int main(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 2}
 - {type: Pressure, name: D, P: 0}
 - {type: Leaflet, name: AV, from: P, to: D, CQ: 10, Kp: 100, Kf: 0, Kb: 0, Kv: 0, max_deg: 60, ref_deg: 60}
)YAML");
    EventSensitivityControls c;c.parameter=100;c.delta=1.;c.max_dt=.0004;c.root_tol=1e-11;
    const EventEvaluator kp=[&](double p,double h,double rt){
        auto x=cfg;x.branches[0].kp=p;return hybrid_event_trace(x,.2,h,rt);};
    const auto result=event_time_sensitivity(kp,c);
    if(result.status!=EventSensitivityStatus::qualified)std::cerr<<result.detail<<'\n';
    require(result.status==EventSensitivityStatus::qualified&&result.derivatives.size()==1,"Native impact sensitivity");
    const auto& d=result.derivatives.front();
    const double hit=exact_hit(100,2,cfg.branches[0].stop),exact=-hit/200.;
    require(d.kind=="upper_impact"&&std::abs(d.time_s-hit)<.001,"Native impact time");
    require(std::abs(d.derivative_s_per_unit-exact)<.025*std::abs(exact),"Energy-integral impact derivative");
    const EventEvaluator dp=[&](double p,double h,double rt){
        auto x=cfg;x.nodes[0].pext=p;return hybrid_event_trace(x,.2,h,rt);};
    c.parameter=2;c.delta=.02;
    const auto q=event_time_sensitivity(dp,c);
    require(q.status==EventSensitivityStatus::qualified&&q.derivatives.size()==1,"Pressure impact sensitivity");
    const double exact_dp=-hit/4;
    require(std::abs(q.derivatives[0].derivative_s_per_unit-exact_dp)<.025*std::abs(exact_dp),"Pressure derivative");
    // A horizon crossing destroys event correspondence, even if one
    // side is a perfectly valid solve. Do not report a number.
    c.parameter=100;c.delta=10.;
    const EventEvaluator crossing=[&](double p,double h,double rt){
        auto x=cfg;x.branches[0].kp=p;return hybrid_event_trace(x,hit+.001,h,rt);};
    const auto bad=event_time_sensitivity(crossing,c);
    require(bad.status==EventSensitivityStatus::changed_sequence&&bad.derivatives.empty(),"Event topology changed");
    // Explicit guard regressions, without pretending these synthetic
    // traces are produced by the circulation solver.
    const auto fake=[&](double speed,bool immediate,bool coincident){
        return event_time_sensitivity([&](double p,double,double rt){
            const double t=.1+p*1e-4;
            EventTrace e{{"AV","upper_impact",t,immediate?t:t-rt/2,t,speed,0}};
            if(coincident)e.push_back({"MV","lower_impact",t,t-rt/2,t,-1,0});
            return e;
        },c);
    };
    require(fake(0,false,false).status==EventSensitivityStatus::unresolved_event,"Grazing event");
    require(fake(1,true,false).status==EventSensitivityStatus::unresolved_event,"Immediate event");
    require(fake(1,false,true).status==EventSensitivityStatus::unresolved_event,"Coincident event");
    std::cout<<std::setprecision(17)<<"EON_EVENT_SENSITIVITY hit_s "<<d.time_s<<" analytic_hit_s "<<hit
             <<" kp_derivative "<<d.derivative_s_per_unit<<" exact "<<exact
             <<" pressure_derivative "<<q.derivatives[0].derivative_s_per_unit<<" exact_dp "<<exact_dp
             <<" step_defect "<<d.step_defect<<" root_uncertainty "<<d.bracket_uncertainty
             <<" changed_sequence "<<to_string(bad.status)<<'\n';
}
