#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void near(double a,double b,double tol,const char* what){
    if(!std::isfinite(a)||std::abs(a-b)>tol){std::cerr<<what<<": "<<a<<" versus "<<b<<'\n';throw std::runtime_error(what);}
}
void diode(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 0}
 - {type: Pressure, name: B, P: 2}
 - {type: Valve, name: D, from: A, to: B, R: 2, L: 1, Qinit: 1}
)YAML");
    HybridNetwork n(cfg);auto s=n.initial();
    near(s.value.x[n.dof("Q_D")],1,1e-10,"IC");
    const double h=.01;
    double q=1,net=0;
    for(int i=1;i<=100;++i){
        auto a=n.advance(s,i*h);
        q=std::max(0.,(q-2*h)/(1+2*h));
        near(a.state.value.x[n.dof("Q_D")],q,1e-9,"discrete diode");
        net+=h*q;near(a.net_ml[0],h*q,1e-10,"net");
        near(a.reverse_ml[0],0,1e-10,"no reverse");
        s=std::move(a.state);
    }
    near(s.value.x[n.dof("Q_D")],0,1e-10,"seated");
    std::cout<<"inertial diode integral "<<net<<'\n';
}
void area(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Pressure, name: A, P: 4}
 - {type: Pressure, name: B, P: 0}
 - {type: MynardValve, name: AV, from: A, to: B, Amax: 2, Amin: 0.1, length: 1, rho: 1.06, Kvo: 0.0002, Kvc: 0.0002, zeta0: 0.2, Qinit: 0}
)YAML");
    HybridNetwork n(cfg);auto s=n.initial();
    double z=.2;const double rate=4*1333.22*.0002,h=.001;
    for(int i=1;i<=1000;++i){auto a=n.advance(s,i*h);s=std::move(a.state);z=(z+h*rate)/(1+h*rate);}
    near(s.value.x[n.dof("zeta_AV")],z,1e-9,"analytic BE opening");
    const double exact=1-.8*std::exp(-rate);
    near(z,exact,2e-4,"continuous opening");
    auto bad=cfg;bad.branches[0].dynamic_valve->amin=0;bad.branches[0].dynamic_valve->zeta0=0;bad.branches[0].qinit=1;
    bool reject=false;try{(void)HybridNetwork(bad);}catch(const std::invalid_argument&){reject=true;}
    if(!reject)throw std::runtime_error("Nonzero initial flow at zero area accepted");
}
void coupled(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: Chamber, name: LV, Vinit: 50, Ep: 0.1, Ea: 1.0, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, Vinit: 100, C: 4}
 - {type: Leaflet, name: AV, from: LV, to: A, CQ: 25, Kp: 150, Kf: 20, Kb: 0, Kv: 0, max_deg: 75, ref_deg: 75}
 - {type: R, name: ret, from: A, to: LV, R: 2}
)YAML");
    HybridNetwork n(cfg);auto s=n.initial();double net=0;
    std::size_t events=0;double f=0,rev=0;
    for(int i=1;i<=2000;++i){
        auto a=n.advance(s,.001*i);
        for(const auto& e:a.events){
            if(!(e.lo<=e.t&&e.t<=e.hi&&e.hi-e.lo<=1.00001e-9))throw std::runtime_error("invalid root bracket");
            if(e.kind.find("impact")!=std::string::npos)near(e.after,0,1e-8,"impact reset");
            ++events;
        }
        net+=a.net_ml[0]-a.net_ml[1];f+=a.forward_ml[0];rev+=a.reverse_ml[0];
        s=std::move(a.state);
        near(n.inventory(s),150,1e-7,"coupled mass");
        near(s.value.x[n.dof("V_A")]-100,net,1e-7,"shared flow quadrature");
    }
    if(events<4||!(f>0&&rev>0))throw std::runtime_error("Coupled leaflet did not exercise both signs and contact");
    std::cout<<"coupled leaflet events "<<events<<" signed transport "<<f<<" "<<rev<<'\n';
}
void compatibility(const std::filesystem::path& path){
    auto cfg=load_config(path);Network legacy(cfg);auto s=legacy.initial();
    HybridNetwork n(cfg);auto h=n.initial();
    for(int i=1;i<=800;++i){
        const auto t=.001*i;
        s=legacy.step(t,.001,s);
        auto a=n.advance(h,t);h=std::move(a.state);
        for(std::size_t j=0;j<cfg.nodes.size();++j){
            near(h.value.x[n.dof("P_"+cfg.nodes[j].name)],s.p[j],2e-5,"Liang pressure");
            near(h.value.x[n.dof("V_"+cfg.nodes[j].name)],s.v[j],2e-5,"Liang volume");
        }
        for(std::size_t j=0;j<cfg.branches.size();++j)
            near(h.value.x[n.dof("Q_"+canonical_branch(cfg.branches[j].name))],s.q[j],2e-4,"Liang flow");
    }
    std::cout<<"Liang original-input BE first-beat compatibility passed\n";
}
int main(int argc,char** argv){
    if(argc!=2)throw std::runtime_error("Expected examples directory");
    std::cerr<<"test diode\n";diode();std::cerr<<"test area\n";area();std::cerr<<"test coupled\n";coupled();
    std::cerr<<"test Liang\n";
    compatibility(std::filesystem::path(argv[1])/"liang_biv.yaml");
    compatibility(std::filesystem::path(argv[1])/"liang_fontan.yaml");
}
