#include <eoncardio0d/experimental/hybrid_coupling_adapter.hpp>
#include <eoncardiocoupling/cardio1d_adapter.hpp>
#include <yaml-cpp/yaml.h>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>

using namespace eon::cardio;
namespace ex=eon::cardio::experimental;
namespace co=eon::cardio::coupling;
int main(int argc,char** argv)try{
    if(argc!=2)throw std::invalid_argument("usage: test_hybrid_native_1d evidence.csv");
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 75.00616}
 - {type: Pressure, name: D, P: 75.00616}
 - {type: C, name: A, C: 2, Vinit: 140}
 - {type: R, name: in, from: P, to: A, R: 1}
 - {type: R, name: out, from: A, to: D, R: 1}
)YAML");
    for(auto& node:cfg.nodes)if(node.activation==Activation::pressure)node.pext=10000/co::pa_per_mmhg;
    ex::HybridFeedbackControls ctl;ctl.control_dt=.01;ctl.max_dt=.0002;
    ex::HybridResistanceBinding b{"r","A","in",80.,.1,.02,.1,.01,.5,2.};
    // Actual nonlinear finite-volume vessel, both ports external. The
    // coupling checkout owns its native accepted-state overlay and adapter.
    auto vessel=std::make_unique<eon::cardio1d::CoupledNetwork>(YAML::Load(R"YAML(
blood: {rho: 1060, mu: 0.004, sigma: 0.5}
solver: {Period: 1.0, Ccfl: 0.5}
network:
  - {label: artery, sn: 1, tn: 2, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, inlet: external, outletType: external}
)YAML"));
    if(vessel->ports().size()!=2||vessel->ports()[0].node!=1||vessel->ports()[1].node!=2)
        throw std::runtime_error("Unexpected native port order");
    const double v1initial=vessel->volume();
    std::vector<std::unique_ptr<co::Model>> models;
    models.push_back(std::make_unique<ex::HybridCouplingAdapter>(cfg,std::vector<std::string>{"P","D"},
        std::vector<ex::HybridResistanceBinding>{b},ctl));
    models.push_back(std::make_unique<co::Cardio1DAdapter>(std::move(vessel)));
    co::Coupler c(std::move(models),{{"prox",{{0,0},{1,1}},10000.},{"dist",{{0,1},{1,0}},10000.}});
    co::Options o;o.abs_flow_tol=1e-13;o.rel_flow_tol=1e-9;o.flow_scale_m3_s=1e-5;
    auto inventory=[&](){return co::Vector{
        dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).storage_change_m3(),
        dynamic_cast<const co::Cardio1DAdapter&>(c.model(1)).network().volume()-v1initial};};
    std::ofstream raw(argv[1]);
    if(!raw)throw std::runtime_error("Cannot write native evidence");
    raw<<std::setprecision(17)<<"t0,t1,v0_before,v1_before,v0_after,v1_after,q0_p_m3,q0_d_m3,q1_in_m3,q1_out_m3,p_prox_pa,p_dist_pa,r_scale,control_ticks\n";
    std::size_t steps=0;
    double max_local=0,max_global=0,max_junction=0,exchange=0;
    constexpr int windows=200;
    constexpr double end=.08;
    for(int k=0;k<windows;++k){
        const double target=end*(static_cast<double>(k+1)/windows);
        while(c.time_s()<target){
            if(++steps>2000)throw std::runtime_error("Accepted-step budget");
            auto old=inventory();const double dt=target-c.time_s();
            const auto r=c.step_with_retry(dt,std::min(dt,1e-9),o,18);
            const auto v=inventory();const auto& f=r.inward_volume_m3;
            const auto& n=dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).network();
            if(n.time_s()!=c.time_s()||
               dynamic_cast<const co::Cardio1DAdapter&>(c.model(1)).network().time()!=c.time_s())
                throw std::runtime_error("Native clock mismatch");
            for(std::size_t j=0;j<2;++j)
                max_local=std::max(max_local,std::abs(v[j]-old[j]-f[j][0]-f[j][1]));
            for(double x:r.junction_volume_residual_m3)max_junction=std::max(max_junction,std::abs(x));
            max_global=std::max(max_global,std::abs(v[0]+v[1]));
            exchange+=std::abs(f[0][0])+std::abs(f[0][1]);
            raw<<r.start_s<<','<<r.end_s<<','<<old[0]<<','<<old[1]<<','<<v[0]<<','<<v[1]<<','
               <<f[0][0]<<','<<f[0][1]<<','<<f[1][0]<<','<<f[1][1]<<','<<r.pressure_pa[0]<<','
               <<r.pressure_pa[1]<<','<<n.scale("r")<<','<<n.stats().ticks<<'\n';
        }
    }
    raw.close();if(!raw)throw std::runtime_error("Native evidence write failed");
    const auto& n=dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).network();
    if(!(c.time_s()==end&&n.stats().ticks==8&&max_local<1e-11&&max_global<1e-10&&max_junction<1e-12&&
         exchange>1e-10&&std::abs(n.scale("r")-1)>1e-5))
        throw std::runtime_error("Hybrid/native 1D conservation, exchange or feedback qualification");
    std::cout<<std::setprecision(17)<<"native nonlinear 1D local_m3="<<max_local
             <<" global_m3="<<max_global<<" junction_m3="<<max_junction<<" R_scale="<<n.scale("r")<<'\n';
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
