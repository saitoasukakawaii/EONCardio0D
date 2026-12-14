#include <eoncardio0d/experimental/hybrid_coupling_adapter.hpp>
#include <eoncardiocoupling/cardio1d_adapter.hpp>
#include <yaml-cpp/yaml.h>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <locale>
using namespace eon::cardio;
namespace ex=eon::cardio::experimental;
namespace co=eon::cardio::coupling;

void run(const std::string& path,unsigned windows){
    // Moderately driven, pressurized synthetic loop, not an anatomical
    // or clinical parameter set. Both native ports are genuine.
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 75}
 - {type: Pressure, name: D, P: 75}
 - {type: Chamber, name: LV, Vinit: 150, V0: 10, Ep: 0.5, Ea: 0.25, activation: cosine, start: 0, rise: 0.3, fall: 0.2}
 - {type: C, name: A, C: 2, Vinit: 150}
 - {type: Valve, name: AV, from: LV, to: P, R: 0.6}
 - {type: R, name: bed, from: D, to: A, R: 1.5}
 - {type: Valve, name: MV, from: A, to: LV, R: 0.6}
)YAML");
    for(auto& n:cfg.nodes)if(n.activation==Activation::pressure)n.pext=10000/co::pa_per_mmhg;
    ex::HybridFeedbackControls ctl;ctl.control_dt=.01;ctl.max_dt=.00025;
    std::vector<ex::HybridResistanceBinding> bindings{{"r","A","bed",80,.1,.01,.15,.03,.5,2}};
    auto vessel=std::make_unique<eon::cardio1d::CoupledNetwork>(YAML::Load(R"YAML(
blood: {rho: 1060, mu: 0.004, sigma: 0.5}
solver: {Period: 1.0, Ccfl: 0.5}
network:
 - {label: artery, sn: 1, tn: 2, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, inlet: external, outletType: external}
)YAML"));
    const double initial1=vessel->volume();
    std::vector<std::unique_ptr<co::Model>> models;
    models.push_back(std::make_unique<ex::HybridCouplingAdapter>(cfg,std::vector<std::string>{"P","D"},bindings,ctl));
    models.push_back(std::make_unique<co::Cardio1DAdapter>(std::move(vessel)));
    co::Coupler c(std::move(models),{{"prox",{{0,0},{1,0}},10000.},{"dist",{{0,1},{1,1}},10000.}});
    co::Options o;o.abs_flow_tol=1e-13;o.rel_flow_tol=1e-9;o.flow_scale_m3_s=1e-5;
    const auto n0=[&]()->const ex::HybridFeedbackNetwork&{return dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).network();};
    const auto n1=[&]()->const co::Cardio1DAdapter&{return dynamic_cast<const co::Cardio1DAdapter&>(c.model(1));};
    const auto inventory=[&](){return co::Vector{(n0().inventory_ml()-300)*1e-6,n1().network().volume()-initial1};};
    std::ofstream raw(path);raw.imbue(std::locale::classic());raw<<std::setprecision(17);
    if(!raw)throw std::runtime_error("Cannot write complete-cycle evidence");
    raw<<"t0,t1,v0_before,v1_before,v0_after,v1_after,q0_p_m3,q0_d_m3,q1_in_m3,q1_out_m3,p_prox_pa,p_dist_pa,P_LV,V_LV,P_A,V_A,Q_AV,Q_MV,I_AV,I_MV,I_bed,r_scale,control_ticks\n";
    std::size_t count=0;
    for(unsigned k=1;k<=windows;++k){
        const double target=static_cast<double>(k)/windows;
        while(c.time_s()<target){
            if(++count>4*windows)throw std::runtime_error("Cycle accepted window budget");
            const auto old=inventory();const double h=target-c.time_s();
            const auto z=c.step_with_retry(h,std::min(h,1e-9),o,18);
            const auto v=inventory();const auto& f=z.inward_volume_m3;
            const auto& n=n0();const auto val=[&](const std::string& name){return n.state().value.x[n.dof(name)];};
            if(c.time_s()!=n.time_s()||c.time_s()!=n1().network().time()||std::abs(v[0]+v[1])>1e-10)
                throw std::runtime_error("Cycle clock or inventory mismatch");
            for(std::size_t i=0;i<2;++i)if(std::abs(v[i]-old[i]-f[i][0]-f[i][1])>1e-11)
                throw std::runtime_error("Cycle local ledger");
            for(double x:z.junction_volume_residual_m3)if(std::abs(x)>1e-12)throw std::runtime_error("Cycle junction ledger");
            if(val("V_LV")<=0||val("V_A")<=0)throw std::runtime_error("Nonpositive chamber volume");
            raw<<z.start_s<<','<<z.end_s<<','<<old[0]<<','<<old[1]<<','<<v[0]<<','<<v[1]<<','
               <<f[0][0]<<','<<f[0][1]<<','<<f[1][0]<<','<<f[1][1]<<','<<z.pressure_pa[0]<<','<<z.pressure_pa[1]<<','
               <<val("P_LV")<<','<<val("V_LV")<<','<<val("P_A")<<','<<val("V_A")<<','<<val("Q_AV")<<','<<val("Q_MV")<<','
               <<n.transport_ml()[0]<<','<<n.transport_ml()[2]<<','<<n.transport_ml()[1]<<','<<n.scale("r")<<','<<n.stats().ticks<<'\n';
        }
    }
    raw.close();if(!raw||c.time_s()!=1.||n0().stats().ticks!=100)throw std::runtime_error("Incomplete cycle");
    std::cout<<"EON_NATIVE_ACTIVE_CYCLE windows "<<count<<" time "<<c.time_s()<<" ticks "<<n0().stats().ticks<<'\n';
}
int main(int argc,char** argv)try{
    if(argc!=2)throw std::invalid_argument("usage: test_native_cycle output_prefix");
    run(std::string(argv[1])+".coarse.csv",1000);
    run(std::string(argv[1])+".fine.csv",2000);return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
