#include <eoncardio0d/experimental/hybrid_time.hpp>
#include <iostream>
#include <iomanip>
#include <stdexcept>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void require(bool b,const char* why){if(!b)throw std::runtime_error(why);}
Config rc(){
    return parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: S, P: 10}
 - {type: C, name: C, C: 2, Vinit: 0}
 - {type: R, name: R, from: S, to: C, R: 3}
)YAML");
}
double run_rc(double h,bool adaptive,double rel,TimeStats& stats){
    HybridNetwork net(rc());TimeControls c;c.initial_dt=h;c.max_dt=adaptive?.5:h;c.adaptive=adaptive;c.relative=rel;c.absolute_factor=rel*.01;
    HybridTimeIntegrator time(net,net.initial(),c);
    const auto a=time.advance(6);
    stats=a.stats;
    const double exact=20*(1-std::exp(-1.));
    const double v=a.state.value.x[net.dof("V_C")];
    require(std::abs(v-a.net_ml[0])<1e-7,"RC flux");
    require(a.stats.max_inventory_drift<1e-7&&a.stats.max_local_balance<1e-7,"RC mass");
    require(a.stats.bdf2>0,"RC never used BDF2");
    require(!adaptive||a.stats.max_accepted_estimate<=1,"Defect control");
    return std::abs(v-exact);
}
void convergence(){
    TimeStats a,b,c,d;
    const auto e1=run_rc(.12,false,1e-4,a),e2=run_rc(.06,false,1e-4,b);
    require(e1/e2>3.5&&e1/e2<4.5,"BDF2 second order");
    const auto e3=run_rc(.4,true,1e-3,c),e4=run_rc(.4,true,1e-5,d);
    require(e4<e3&&d.attempts>c.attempts&&d.rejected>0,"Adaptive refinement");
    require(c.bdf2>c.be&&e3<.01,"Loose-tolerance startup must use BDF2 and retain accuracy");
    std::cout<<std::setprecision(17)<<"RC fixed errors "<<e1<<" "<<e2<<" ratio "<<e1/e2
        <<" adaptive errors "<<e3<<" "<<e4<<" attempts "<<c.attempts<<" "<<d.attempts
        <<" BDF2 "<<c.bdf2<<" "<<d.bdf2<<" rejected "<<c.rejected<<" "<<d.rejected<<'\n';
}
void diode(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 0}
 - {type: Pressure, name: B, P: 2}
 - {type: Valve, name: D, from: A, to: B, R: 2, L: 1, Qinit: 1}
)YAML");
    HybridNetwork n(cfg);TimeControls c;c.initial_dt=.002;c.max_dt=.002;
    HybridTimeIntegrator t(n,n.initial(),c);
    const auto a=t.advance(1.);
    require(a.stats.bdf2>0&&a.stats.restarts>0&&a.stats.be>1,"diode did not restart");
    require(std::abs(a.state.value.x[n.dof("Q_D")])<1e-9&&a.reverse_ml[0]<1e-9,"diode closure");
    const double exact=.5-.5*std::log(2.);
    require(std::abs(a.net_ml[0]-exact)<.001,"diode transport exact");
    std::cout<<"diode transport "<<a.net_ml[0]<<" exact "<<exact<<" restarts "<<a.stats.restarts<<'\n';
    TimeControls ac;ac.adaptive=true;ac.initial_dt=.03;ac.max_dt=.05;
    ac.relative=1e-4;ac.absolute_factor=1e-6;
    HybridTimeIntegrator adapt(n,n.initial(),ac);
    const auto b=adapt.advance(1.);
    require(b.stats.rejected>0&&b.stats.bdf2>0&&b.stats.restarts>0,"Adaptive diode controls");
    require(b.stats.max_accepted_estimate<=1&&std::abs(b.state.value.x[n.dof("Q_D")])<1e-9&&
        b.reverse_ml[0]<1e-9,"Adaptive valve feasibility");
    require(std::abs(b.net_ml[0]-exact)<.0002,"Adaptive diode analytic integral");
    std::cout<<"adaptive diode transport "<<b.net_ml[0]<<" error "<<std::abs(b.net_ml[0]-exact)
        <<" BDF2 "<<b.stats.bdf2<<" BE "<<b.stats.be<<" rejected "<<b.stats.rejected<<'\n';
}
void leaf(){
    auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: Leaflet, name: AV, from: LV, to: A, CQ: 25, Kp: 150, Kf: 20, Kb: 0, Kv: 0, max_deg: 75, ref_deg: 75}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    HybridNetwork n(cfg);TimeControls c;c.initial_dt=.001;c.max_dt=.001;
    HybridTimeIntegrator t(n,n.initial(),c);
    const auto a=t.advance(2.);
    require(a.events.size()>=4&&a.stats.restarts>0&&a.stats.bdf2>0,"leaf events and BDF2");
    require(a.stats.max_local_balance<1e-7&&a.stats.max_inventory_drift<1e-7,"leaf balance");
    require(a.forward_ml[0]>0&&a.reverse_ml[0]>0,"leaf signed flow");
    for(const auto& e:a.events)require(e.hi-e.lo<=1.00001e-9&&e.t>=e.lo&&e.t<=e.hi,"root bracket");
    std::cout<<"leaf events "<<a.events.size()<<" BDF2 "<<a.stats.bdf2<<" restarts "<<a.stats.restarts
        <<" mass "<<a.stats.max_inventory_drift<<" local "<<a.stats.max_local_balance<<'\n';
}
void zero(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: A, P: 4}
 - {type: Pressure, name: B, P: 0}
 - {type: MynardValve, name: D, from: A, to: B, Amax: 2, Amin: 0, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0002, zeta0: 0, Qinit: 0}
)YAML");
    HybridNetwork n(cfg);TimeControls c;c.initial_dt=.001;c.max_dt=.001;
    HybridTimeIntegrator t(n,n.initial(),c);const auto a=t.advance(.1);
    require(a.stats.bdf2==0&&a.stats.zero_area_be==a.stats.be&&a.stats.be>0,"zero area silently promoted to BDF2");
    require(a.state.value.x[n.dof("zeta_D")]>0,"zero area reopening");
}
void variable_and_rollback(){
    HybridNetwork net(rc());TimeControls c;c.initial_dt=.2;c.max_dt=.2;
    HybridTimeIntegrator time(net,net.initial(),c);
    double last_t=0,old_h=0,v=0,older_v=0,flux=0,max_error=0;
    const std::vector<double> grid{.08,.18,.25,.36,.46,.59,.68,.8,.96,1.04};
    for(double t:grid){
        const double h=t-last_t;
        double next;
        if(old_h==0)next=(v+h*10/3)/(1+h/6);
        else{
            const double ratio=h/old_h,a=(1+2*ratio)/(1+ratio),b=ratio*ratio/(1+ratio);
            next=(a*v-b*(older_v-v)+h*10/3)/(a+h/6);
        }
        const auto result=time.advance(t);
        flux+=result.net_ml[0];
        const double got=result.state.value.x[net.dof("V_C")];
        max_error=std::max(max_error,std::abs(got-next));
        require(std::abs(got-next)<1e-8&&std::abs(got-flux)<1e-8,"variable BDF2 recurrence");
        older_v=v;v=next;last_t=t;old_h=h;
    }
    require(time.stats().bdf2==grid.size()-1,"unexpected variable-order fallback");
    TimeControls bad;bad.adaptive=true;bad.initial_dt=.2;bad.min_dt=.2;bad.max_dt=.2;
    bad.relative=1e-12;bad.absolute_factor=1e-14;
    HybridTimeIntegrator fail(net,net.initial(),bad);
    bool rejected=false;
    try{(void)fail.advance(.2);}catch(const SolveFailure&){rejected=true;}
    require(rejected&&fail.state().value.time_s==0&&fail.state().value.x[net.dof("V_C")]==0&&
        fail.stats().be==0&&fail.stats().bdf2==0&&!fail.has_history(),"rejected step mutated accepted state");
    std::cout<<"variable BDF2 recurrence max error "<<max_error<<"; rejected startup rollback passed\n";
}
int main(){convergence();variable_and_rollback();diode();leaf();zero();}
