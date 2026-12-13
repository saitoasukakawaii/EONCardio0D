#include <eoncardio0d/experimental/hybrid_coupling_adapter.hpp>
#include <eoncardiocoupling/reference_models.hpp>
#include <iostream>
#include <sstream>
using namespace eon::cardio;
namespace ex=eon::cardio::experimental;
namespace co=eon::cardio::coupling;
co::Coupler fixture(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 80}
 - {type: Pressure, name: D, P: 80}
 - {type: C, name: A, C: 2, Vinit: 150}
 - {type: R, name: in, from: P, to: A, R: 1}
 - {type: R, name: out, from: A, to: D, R: 1}
)YAML");
    ex::HybridFeedbackControls ctl;ctl.control_dt=.01;ctl.max_dt=.001;
    ex::HybridResistanceBinding b{"r","A","in",80,.1,.02,.1,.02,.5,2};
    std::vector<std::unique_ptr<co::Model>> m;
    m.push_back(std::make_unique<ex::HybridCouplingAdapter>(cfg,std::vector<std::string>{"P","D"},
        std::vector<ex::HybridResistanceBinding>{b},ctl));
    m.push_back(std::make_unique<co::LinearTube>(.3,4e-4,1060,5.,30,80*co::pa_per_mmhg));
    return co::Coupler(std::move(m),{{"prox",{{0,0},{1,1}},80*co::pa_per_mmhg},
        {"dist",{{0,1},{1,0}},80*co::pa_per_mmhg}});
}
int main(){
    auto a=fixture(),b=fixture();
    co::Options o;o.abs_flow_tol=1e-13;o.rel_flow_tol=1e-9;
    for(int i=0;i<8;++i)a.step(.01,o);
    std::ostringstream saved;a.save_checkpoint(saved);
    std::istringstream input(saved.str());b.load_checkpoint(input);
    for(int i=0;i<8;++i){
        auto x=a.step(.01,o),y=b.step(.01,o);
        if(x.pressure_pa!=y.pressure_pa||x.inward_volume_m3!=y.inward_volume_m3)
            throw std::runtime_error("Coupled restart mismatch");
    }
    std::ostringstream aa,bb;a.save_checkpoint(aa);b.save_checkpoint(bb);
    if(aa.str()!=bb.str())throw std::runtime_error("Coupled checkpoint final mismatch");
    // Reject an inconsistent outer clock without publishing any state.
    auto broken=saved.str();const auto begin=broken.find(' ',broken.find(' ')+1)+1;
    const auto finish=broken.find(' ',begin);
    broken.replace(begin,finish-begin,"0.07");std::istringstream bad(broken);
    bool rejected=false;try{b.load_checkpoint(bad);}catch(const std::exception&){rejected=true;}
    std::ostringstream after;b.save_checkpoint(after);
    if(!rejected||after.str()!=bb.str())throw std::runtime_error("Coupled restore rollback");
    std::cout<<"EON_COUPLED_CHECKPOINT bytes "<<saved.str().size()<<" resumed "<<a.time_s()<<'\n';
}
