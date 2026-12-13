#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void require(bool b,const char* s){if(!b)throw std::runtime_error(s);}
int main(){
    auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: S, P: 80}
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: MynardValve, name: AV, from: LV, to: A, Amax: 0.7, Amin: 0, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0003, zeta0: 0, Qinit: 0}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    const std::vector<HybridFeedbackBinding> bindings{
      {"hr","S","heart_rate",HybridEffector::heart_rate,100,.1,.5,.5,.07,40,120},
      {"e","S","LV",HybridEffector::elastance_scale,100,.1,.02,.3,.05,.5,2},
      {"r","A","ret",HybridEffector::resistance_scale,30,.1,.01,.15,.03,.5,2},
      {"v","S","A",HybridEffector::unstressed_volume,100,.1,.02,.5,.06,0,5}};
    HybridFeedbackControls ctl;ctl.control_dt=.025;ctl.max_dt=.001;
    const auto pa=HybridFeedbackNetwork::pressure_pa_per_mmhg();
    auto a=HybridFeedbackNetwork::with_effectors(cfg,bindings,ctl);
    a.advance_ports(0,.375,{"S"},{85*pa});
    const auto saved=a.checkpoint();
    auto b=HybridFeedbackNetwork::with_effectors(cfg,bindings,ctl);
    b.restore_checkpoint(saved);
    require(b.checkpoint()==saved,"Initial checkpoint roundtrip");
    // Restore after a different future trajectory, then compare the
    // complete history after identical public advancement boundaries.
    b.advance(.55);b.restore_checkpoint(saved);
    for(double t:{.51,.95,1.375,1.6}){
        const double now=a.time_s();
        const auto qa=a.advance_ports(now,t-now,{"S"},{75*pa});
        const auto qb=b.advance_ports(now,t-now,{"S"},{75*pa});
        require(qa==qb&&a.checkpoint()==b.checkpoint(),"Restart trajectory not bit identical");
    }
    require(a.stats().zero_area_remaps>0&&a.beat_count()>0&&a.stats().ticks>0,"Expected active feedback histories");
    const auto before=b.checkpoint();
    auto reject=[&](const std::string& s){
        bool bad=false;try{b.restore_checkpoint(s);}catch(const std::invalid_argument&){bad=true;}
        require(bad&&b.checkpoint()==before,"Invalid checkpoint changed state");
    };
    reject(saved.substr(0,saved.size()/2));
    auto corrupted=saved;corrupted[corrupted.size()/2]=corrupted[corrupted.size()/2]=='x'?'y':'x';reject(corrupted);
    reject(saved+" trailing");
    auto wrong=bindings;wrong[0].gain=.6;
    auto mismatch=HybridFeedbackNetwork::with_effectors(cfg,wrong,ctl);
    const auto wrong_before=mismatch.checkpoint();bool bad=false;
    try{mismatch.restore_checkpoint(saved);}catch(const std::invalid_argument&){bad=true;}
    require(bad&&mismatch.checkpoint()==wrong_before,"Wrong configuration accepted");
    // Adaptive BDF2 stores all state at public boundaries. The solver's
    // documented per-window restart rule makes the next trajectory exact.
    auto rc=parse_yaml("hr: 60\nmodules:\n - {type: Pressure, name: S, P: 10}\n - {type: C, name: A, C: 2, Vinit: 1}\n - {type: R, name: feed, from: S, to: A, R: 3}\n");
    ctl.adaptive=true;ctl.control_dt=.125;ctl.max_dt=.01;ctl.relative=1e-5;
    HybridFeedbackNetwork c(rc,{},ctl),d(rc,{},ctl);
    c.advance(.25);d.restore_checkpoint(c.checkpoint());c.advance(.5);d.advance(.5);
    require(c.stats().bdf2>0&&c.checkpoint()==d.checkpoint(),"Adaptive restart history");
    std::cout<<std::setprecision(17)<<"EON_HYBRID_CHECKPOINT bytes "<<saved.size()<<" resumed_time "<<a.time_s()
             <<" beat_count "<<a.beat_count()<<" ticks "<<a.stats().ticks<<" adaptive_bdf2 "<<c.stats().bdf2
             <<" mass "<<a.stats().mass_error<<'\n';
}
