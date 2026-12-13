#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <eoncardio0d/experimental/area_endpoint.hpp>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void near(double a,double b,double tol,const char* what){
    if(!std::isfinite(a)||std::abs(a-b)>tol){std::cerr<<std::setprecision(17)<<what<<": "<<a<<" vs "<<b<<'\n';throw std::runtime_error(what);}
}
void map_test(){
    MynardValve v{2,0,1,.0002,.0003,1.06,0};
    auto e=area_endpoint(v,0,0,-3,.01);
    near(e.flow,0,0,"sealed flow");near(e.area,0,0,"sealed area");
    e=area_endpoint(v,0,0,3,.001);
    if(!(e.flow>0&&e.opening>0))throw std::runtime_error("No reopening");
    for(double p:{-8.,-1.,-.02,.02,1.,8.}){
        const double z=.3,q=4,h=.002,d=1e-6;
        auto a=area_endpoint(v,z,q,p,h);
        auto b=area_endpoint(v,z,q,p+d,h);
        auto c=area_endpoint(v,z,q,p-d,h);
        near(a.opening_dp,(b.opening-c.opening)/(2*d),1e-7,"opening Jacobian");
        near(a.flow_dp,(b.flow-c.flow)/(2*d),1e-6,"flow Jacobian");
        near(v.length*(a.flow-q)/h+.5*a.flow*std::abs(a.flow)/a.area,
             a.area*1333.22*p/v.rho,1e-8,"original signed momentum");
    }
    for(double z:{1e-40,1e-80,1e-120,1e-200}){
        auto a=area_endpoint(v,z,z,-2,.001);
        if(!(a.area>0&&a.opening>0&&std::isfinite(a.flow)))throw std::runtime_error("Artificial closure floor");
        near(a.flow/a.area,area_endpoint(v,z*10,z*10,-2,.001).flow/
             area_endpoint(v,z*10,z*10,-2,.001).area,1e-9,"scale-consistent tiny area");
    }
    bool rejected=false;try{(void)area_endpoint(v,0,1,-2,.001);}catch(const std::invalid_argument&){rejected=true;}
    if(!rejected)throw std::runtime_error("Inconsistent closed flow accepted");
}
void coupled(){
    auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: MynardValve, name: AV, from: LV, to: A, Amax: 0.7, Amin: 0, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0003, zeta0: 0, Qinit: 0}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    HybridNetwork net(cfg);auto s=net.initial();
    near(s.value.x[net.dof("Q_AV")],0,0,"closed IC");
    near(s.value.x[net.dof("zeta_AV")],0,0,"opening IC");
    double net_volume=0,forward=0,reverse=0,max_drift=0,max_graph=0;
    for(int i=1;i<=4000;++i){
        const double t=.0005*i;
        const auto step=net.advance(s,t);
        const auto& x=step.state.value.x;
        if(step.substeps!=1)throw std::runtime_error("Unexpected subdivisions in fixed-step fixture");
        auto e=area_endpoint(*cfg.branches[0].dynamic_valve,s.value.x[net.dof("zeta_AV")],
            s.value.x[net.dof("Q_AV")],x[net.dof("P_LV")]-x[net.dof("P_A")],t-s.value.time_s);
        max_graph=std::max(max_graph,std::abs(e.flow-x[net.dof("Q_AV")]));
        near(x[net.dof("zeta_AV")],e.opening,1e-10,"assembled opening");
        net_volume+=step.net_ml[0]-step.net_ml[1];forward+=step.forward_ml[0];reverse+=step.reverse_ml[0];
        s=step.state;
        max_drift=std::max(max_drift,std::abs(net.inventory(s)-150));
        near(net.inventory(s),150,1e-8,"mass");
        near(s.value.x[net.dof("V_A")]-100,net_volume,1e-8,"shared transport");
    }
    if(!(forward>0&&reverse>0)||max_graph>1e-9)throw std::runtime_error("Coupled valve graph/transport failed");
    std::cout<<std::setprecision(17)<<"coupled: forward "<<forward<<" reverse "<<reverse<<" mass drift "<<max_drift<<" graph "<<max_graph<<'\n';
}
int main(){map_test();coupled();}
