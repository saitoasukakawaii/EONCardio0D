#include <eoncardio0d/experimental/phase_tangent.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio::phase;
// Source mapping from the merged DOYLE-04 benchmark; no numerical driver copied.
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
    if(argc!=4)throw std::invalid_argument("doyle_observable_tangent CASE PARAM COUNT");
    const std::string name=argv[1],key=argv[2];
    const auto parsed=std::stoul(argv[3]);if(parsed<100||parsed>10000||parsed%100)throw std::invalid_argument("Invalid grid");
    const auto count=static_cast<unsigned>(parsed);
    const bool biv=name=="biv";const Network network(model(name));
    Parameter p{ParameterKind::relative_resistance,1,all_phases};
    if(key=="Cv")p={ParameterKind::relative_compliance,biv?3u:2u,all_phases};
    else if(key=="Cls")p={ParameterKind::relative_compliance,0,1};
    else if(key!="Rc")throw std::invalid_argument("Unknown parameter");
    const Grid grid{{count,count},Scheme::trapezoidal};
    unsigned j=0;std::size_t previous=all_phases;
    std::cout<<std::setprecision(17);
    const auto result=periodic_observable_tangent(network,5000.,grid,p,
        [&](std::size_t k,double t,const State&,const ObservableTangent& d){
            if(k!=previous){j=0;previous=k;}
            if(j++%(count/100))return;
            std::cout<<t/network.period_s()<<','<<k;
            for(const auto* v:{&d.v,&d.p,&d.q,&d.net_ml})for(double z:*v)std::cout<<','<<z;
            std::cout<<'\n';
        });
    std::cerr<<std::setprecision(17)<<result.max_inventory_tangent_ml<<' '
        <<result.max_step_tangent_balance_ml<<' '<<result.max_cycle_tangent_balance_ml<<' '<<result.closure_tangent_ml<<'\n';
}
