#include <eoncardio0d/experimental/hybrid_coupling_adapter.hpp>
#include <eoncardiocoupling/reference_models.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio;
namespace ex=eon::cardio::experimental;
namespace co=eon::cardio::coupling;
int main(){
    // Closed two-domain RC/linear acoustic tube, not native patient anatomy.
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 80}
 - {type: Pressure, name: D, P: 80}
 - {type: C, name: A, C: 2, Vinit: 150}
 - {type: R, name: in, from: P, to: A, R: 1}
 - {type: R, name: out, from: A, to: D, R: 1}
)YAML");
    ex::HybridFeedbackControls ctl;ctl.control_dt=.01;ctl.max_dt=.001;
    ex::HybridResistanceBinding b{"r","A","in",80,.1,.02,.1,0,.5,2};
    std::vector<std::unique_ptr<co::Model>> m;
    m.push_back(std::make_unique<ex::HybridCouplingAdapter>(cfg,std::vector<std::string>{"P","D"},
        std::vector<ex::HybridResistanceBinding>{b},ctl));
    m.push_back(std::make_unique<co::LinearTube>(.3,4e-4,1060,5.,30,80*co::pa_per_mmhg));
    co::Coupler c(std::move(m),{{"prox",{{0,0},{1,1}},80*co::pa_per_mmhg},
        {"dist",{{0,1},{1,0}},80*co::pa_per_mmhg}});
    co::Options opts;opts.abs_flow_tol=1e-13;opts.rel_flow_tol=1e-9;
    auto volumes=[&](){return co::Vector{
        dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).storage_change_m3(),
        dynamic_cast<const co::LinearTube&>(c.model(1)).storage_change_m3()};};
    double max_local=0,max_global=0,max_junction=0;
    for(int i=0;i<30;++i){
        auto old=volumes();const auto r=c.step(.01,opts);auto v=volumes();
        for(std::size_t j=0;j<v.size();++j)
            max_local=std::max(max_local,std::abs(v[j]-old[j]-r.inward_volume_m3[j][0]-r.inward_volume_m3[j][1]));
        for(double residual:r.junction_volume_residual_m3)max_junction=std::max(max_junction,std::abs(residual));
        max_global=std::max(max_global,std::abs(v[0]+v[1]));
    }
    const auto& n=dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).network();
    if(!(max_local<1e-11&&max_global<1e-10&&max_junction<1e-12&&std::abs(n.scale("r")-1)>1e-5))
        throw std::runtime_error("Coupled tube conservation or active feedback");
    std::cout<<std::setprecision(17)<<"EON_HYBRID_COUPLING local_m3 "<<max_local<<" global_m3 "
        <<max_global<<" junction_m3 "<<max_junction<<" R_scale "<<n.scale("r")<<'\n';
}
