#include <eoncardio0d/experimental/hybrid_coupling_adapter.hpp>
#include <eoncardiocoupling/cardio1d_adapter.hpp>
#include <yaml-cpp/yaml.h>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <sstream>
#include <locale>
#include <string>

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
    // Construct a fresh native domain for the persisted restart; do not
    // obtain the restored domain by cloning its future accepted fields.
    auto fixture=[&](bool wrong_geometry=false){
    auto vessel_cfg=YAML::Load(R"YAML(
blood: {rho: 1060, mu: 0.004, sigma: 0.5}
solver: {Period: 1.0, Ccfl: 0.5}
network:
  - {label: artery, sn: 1, tn: 2, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, inlet: external, outletType: external}
)YAML");
    if(wrong_geometry)vessel_cfg["network"][0]["L"]=.12;
    auto vessel=std::make_unique<eon::cardio1d::CoupledNetwork>(vessel_cfg);
    if(vessel->ports().size()!=2||vessel->ports()[0].node!=1||vessel->ports()[1].node!=2)
        throw std::runtime_error("Unexpected native port order");
    std::vector<std::unique_ptr<co::Model>> models;
    models.push_back(std::make_unique<ex::HybridCouplingAdapter>(cfg,std::vector<std::string>{"P","D"},
        std::vector<ex::HybridResistanceBinding>{b},ctl));
    models.push_back(std::make_unique<co::Cardio1DAdapter>(std::move(vessel)));
    return co::Coupler(std::move(models),{{"prox",{{0,0},{1,1}},10000.},{"dist",{{0,1},{1,0}},10000.}});
    };
    auto c=fixture();
    const auto native=[](const co::Coupler& model)->const co::Cardio1DAdapter&{
        return dynamic_cast<const co::Cardio1DAdapter&>(model.model(1));};
    const auto zero=[](const co::Coupler& model)->const ex::HybridCouplingAdapter&{
        return dynamic_cast<const ex::HybridCouplingAdapter&>(model.model(0));};
    const double v1initial=native(c).network().volume();
    const auto save=[](const co::Coupler& model){
        std::ostringstream s;model.save_checkpoint(s);return s.str();};
    const auto equal_fields=[&](const co::Coupler& a,const co::Coupler& b0){
        const auto aa=native(a).network().committedFields(),bb=native(b0).network().committedFields();
        if(aa.size()!=bb.size())return false;
        for(std::size_t i=0;i<aa.size();++i)
            if(aa[i].label!=bb[i].label||aa[i].area!=bb[i].area||aa[i].flow!=bb[i].flow||
               aa[i].previousArea!=bb[i].previousArea)return false;
        return native(a).last_inward_pressure_work_j()==native(b0).last_inward_pressure_work_j();
    };
    co::Options o;o.abs_flow_tol=1e-13;o.rel_flow_tol=1e-9;o.flow_scale_m3_s=1e-5;
    auto inventory=[&](const co::Coupler& model){return co::Vector{
        zero(model).storage_change_m3(),native(model).network().volume()-v1initial};};
    const std::string path=argv[1];
    std::ofstream raw(path),replay(path+".restart.csv");
    if(!raw||!replay)throw std::runtime_error("Cannot write native evidence");
    const auto* header="t0,t1,v0_before,v1_before,v0_after,v1_after,q0_p_m3,q0_d_m3,q1_in_m3,q1_out_m3,p_prox_pa,p_dist_pa,r_scale,control_ticks\n";
    raw<<std::setprecision(17)<<header;replay<<std::setprecision(17)<<header;
    const auto row=[&](std::ostream& out,const co::StepReport& r,const co::Vector& old,const co::Vector& v,const co::Coupler& model){
        const auto& f=r.inward_volume_m3;const auto& n=zero(model).network();
        out<<r.start_s<<','<<r.end_s<<','<<old[0]<<','<<old[1]<<','<<v[0]<<','<<v[1]<<','
           <<f[0][0]<<','<<f[0][1]<<','<<f[1][0]<<','<<f[1][1]<<','<<r.pressure_pa[0]<<','
           <<r.pressure_pa[1]<<','<<n.scale("r")<<','<<n.stats().ticks<<'\n';
    };
    std::unique_ptr<co::Coupler> resumed;
    std::size_t restart_steps=0,checkpoint_bytes=0;
    double checkpoint_time=0.;
    std::size_t steps=0;
    double max_local=0,max_global=0,max_junction=0,exchange=0;
    constexpr int windows=200;
    constexpr double end=.08;
    for(int k=0;k<windows;++k){
        const double target=end*(static_cast<double>(k+1)/windows);
        while(c.time_s()<target){
            if(++steps>2000)throw std::runtime_error("Accepted-step budget");
            auto old=inventory(c);const double dt=target-c.time_s();
            const auto r=c.step_with_retry(dt,std::min(dt,1e-9),o,18);
            const auto v=inventory(c);const auto& f=r.inward_volume_m3;
            const auto& n=dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).network();
            if(n.time_s()!=c.time_s()||
               dynamic_cast<const co::Cardio1DAdapter&>(c.model(1)).network().time()!=c.time_s())
                throw std::runtime_error("Native clock mismatch");
            for(std::size_t j=0;j<2;++j)
                max_local=std::max(max_local,std::abs(v[j]-old[j]-f[j][0]-f[j][1]));
            for(double x:r.junction_volume_residual_m3)max_junction=std::max(max_junction,std::abs(x));
            max_global=std::max(max_global,std::abs(v[0]+v[1]));
            exchange+=std::abs(f[0][0])+std::abs(f[0][1]);
            row(raw,r,old,v,c);
            if(resumed){
                const auto old2=inventory(*resumed);
                if(resumed->time_s()!=r.start_s)throw std::runtime_error("Restart interval mismatch");
                const auto s=resumed->step_with_retry(dt,std::min(dt,1e-9),o,18);
                const auto v2=inventory(*resumed);
                if(s.start_s!=r.start_s||s.end_s!=r.end_s||s.pressure_pa!=r.pressure_pa||
                   s.inward_volume_m3!=r.inward_volume_m3||s.junction_volume_residual_m3!=r.junction_volume_residual_m3||
                   old2!=old||v2!=v||!equal_fields(c,*resumed)||save(c)!=save(*resumed))
                    throw std::runtime_error("Native nonlinear coupled restart differs from direct continuation");
                row(replay,s,old2,v2,*resumed);++restart_steps;
            }
        }
        if(k==90){ // 36.4 ms, between ticks and with delayed commands pending
            checkpoint_time=c.time_s();const auto payload=save(c);checkpoint_bytes=payload.size();
            {
                std::ofstream file(path+".checkpoint",std::ios::binary);
                file<<payload;file.close();if(!file)throw std::runtime_error("Checkpoint file write failed");
            }
            resumed=std::make_unique<co::Coupler>(fixture());
            {
                std::ifstream file(path+".checkpoint",std::ios::binary);
                if(!file)throw std::runtime_error("Checkpoint file open failed");
                resumed->load_checkpoint(file);
            }
            if(save(*resumed)!=payload||!equal_fields(c,*resumed))
                throw std::runtime_error("Full native checkpoint roundtrip mismatch");
            // Wrong geometry, truncated payload, and mismatched outer
            // clock must all fail before changing either accepted domain.
            auto wrong=fixture(true);const auto wrong_before=save(wrong);
            bool rejected=false;
            try{std::istringstream in(payload);wrong.load_checkpoint(in);}catch(const std::exception&){rejected=true;}
            if(!rejected||save(wrong)!=wrong_before)throw std::runtime_error("Wrong native geometry accepted");
            const auto reject=[&](const std::string& bad){
                bool failed=false;
                try{std::istringstream in(bad);resumed->load_checkpoint(in);}catch(const std::exception&){failed=true;}
                if(!failed||save(*resumed)!=payload)throw std::runtime_error("Bad restart changed accepted coupled state");
            };
            reject(payload.substr(0,payload.size()/2));
            auto wrong_clock=payload;
            const auto begin=wrong_clock.find(' ',wrong_clock.find(' ')+1)+1;
            const auto finish=wrong_clock.find(' ',begin);
            wrong_clock.replace(begin,finish-begin,"0.03");reject(wrong_clock);
        }
    }
    raw.close();replay.close();
    if(!raw||!replay)throw std::runtime_error("Native evidence write failed");
    if(!resumed||restart_steps<100||save(*resumed)!=save(c)||!equal_fields(c,*resumed))
        throw std::runtime_error("Native checkpoint continuation incomplete");
    std::cout<<std::setprecision(17)<<"EON_NATIVE_HYBRID_RESTART time "<<checkpoint_time
             <<" bytes "<<checkpoint_bytes<<" matched_steps "<<restart_steps
             <<" final_time "<<c.time_s()<<'\n';
    const auto& n=dynamic_cast<const ex::HybridCouplingAdapter&>(c.model(0)).network();
    if(!(c.time_s()==end&&n.stats().ticks==8&&max_local<1e-11&&max_global<1e-10&&max_junction<1e-12&&
         exchange>1e-10&&std::abs(n.scale("r")-1)>1e-5))
        throw std::runtime_error("Hybrid/native 1D conservation, exchange or feedback qualification");
    std::cout<<std::setprecision(17)<<"native nonlinear 1D local_m3="<<max_local
             <<" global_m3="<<max_global<<" junction_m3="<<max_junction<<" R_scale="<<n.scale("r")<<'\n';
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
