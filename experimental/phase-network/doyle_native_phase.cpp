#include <eoncardio0d/phase_network.hpp>
#include <iomanip>
#include <iostream>
#include <string>
using namespace eon::cardio::phase;
// Source mapping only. Paper L/min -> native mL/s.
Config model(const std::string& name){
    const bool biv=name=="biv",fail=name=="failing";
    if(!biv&&!fail&&name!="healthy")throw std::invalid_argument("Unknown Doyle case");
    const double T=fail?.78:1.,rc=fail?21.7:15.5,rv=fail?1.4:1.,rpa=fail?1.5:.6;
    auto R=[](double value){return .06*value;};
    Config c;
    c.nodes=biv?std::vector<std::string>{"LV","RV","a","v","p"}:std::vector<std::string>{"LV","a","v","p"};
    std::vector<Storage> d{{fail?28.:20.,0.}},s{{fail?7.:5.,-500.}};
    if(biv){d.push_back({40.,0.});s.push_back({7.5,-100.});}
    for(auto v:std::vector<Storage>{{1.8,2100.},{25.,1500.},{fail?7.68:24.,507.}}){d.push_back(v);s.push_back(v);}
    if(biv){
        c.branches={{"Qa",0,2,R(1.),true},{"Qc",2,3,R(rc)},{"Qv",3,1,R(rv),true},
                    {"Qpa",1,4,R(rpa),true},{"Qpv",4,0,R(1.2),true}};
        c.phases={{"diastole",.7*T,d,{false,true,true,false,true}},
                  {"systole",.3*T,s,{true,true,false,true,false}}};
    }else{
        c.branches={{"Qa",0,1,R(1.),true},{"Qc",1,2,R(rc)},{"Qvpa",2,3,R(rv+rpa)},{"Qpv",3,0,R(1.2),true}};
        c.phases={{"diastole",.7*T,d,{false,true,true,true}},
                  {"systole",.3*T,s,{true,true,true,false}}};
    }
    return c;
}
int main(int argc,char** argv){
    if(argc!=3)throw std::invalid_argument("doyle_native_phase CASE STEPS_PER_PHASE");
    const std::string name=argv[1];const auto parsed=std::stoul(argv[2]);
    if(parsed<100||parsed>10000||parsed%100)throw std::invalid_argument("Grid must be a multiple of 100");
    const auto count=static_cast<unsigned>(parsed);
    const bool biv=name=="biv",fail=name=="failing";
    const Grid grid{{count,count},Scheme::trapezoidal};const Network n(model(name));
    const double T=n.period_s(),rv=(fail?1.4:1.)*.06;const auto stride=count/100;
    unsigned j=0;std::size_t prior=all_phases;
    std::cout<<std::setprecision(17)<<"phase,systole,"<<(biv?"LV,RV,a,v,p,":"LV,a,v,p,")<<"PA,Ppa,Pp,Qa,Qc,Qv,Qpa,Qpv\n";
    const auto p=n.periodic(5000.,grid,[&](std::size_t k,double t,const State& x){
        if(k!=prior){j=0;prior=k;}
        if(j++%stride)return;
        const bool s=k==1;const std::size_t a=biv?2:1,v=a+1,u=a+2;
        const double pa=s?x.p[0]:x.p[a],ppa=biv?(s?x.p[1]:x.p[u]):x.p[v]-rv*x.q[2];
        std::cout<<t/T<<','<<k;
        for(double z:x.v)std::cout<<','<<z/1000.;
        std::cout<<','<<pa<<','<<ppa<<','<<x.p[u];
        for(std::size_t i=0;i<x.q.size();++i){
            std::cout<<','<<x.q[i]*.06;
            if(!biv&&i==2)std::cout<<','<<x.q[i]*.06;
        }
        std::cout<<'\n';
    });
    const auto tC=n.periodic_tangent(5000.,grid,{ParameterKind::relative_compliance,biv?3u:2u,all_phases});
    const auto tR=n.periodic_tangent(5000.,grid,{ParameterKind::relative_resistance,1,all_phases});
    std::cerr<<std::setprecision(17)<<"closure "<<p.closure_ml<<" inventory "<<p.cycle.max_inventory_error_ml
             <<" ledger "<<p.cycle.max_step_balance_ml<<'\n';
    for(const auto& label:{std::string("Cv"),std::string("Rc")}){
        const auto& z=label=="Cv"?tC:tR;std::cerr<<label;
        for(double x:z.initial_volume)std::cerr<<' '<<x;
        std::cerr<<' '<<z.max_residual_ml<<'\n';
    }
}
