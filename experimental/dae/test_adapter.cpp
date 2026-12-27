#include <eoncardio0d/experimental/config_adapter.hpp>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <filesystem>

using namespace eon::cardio;
using namespace eon::cardio::experimental;
void near(double a,double b,double limit,const std::string& name){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>limit){
        std::cerr<<std::setprecision(17)<<name<<": "<<a<<" vs "<<b<<" limit "<<limit<<'\n';
        throw std::runtime_error("Adapter comparison failed");
    }
}
void compare_be(Config cfg,double duration,std::size_t steps){
    // Compare the NEW backend to the independent legacy pressure-eliminated
    // BE implementation at the identical physical time grid. No historical
    // periodic study or published waveform is rerun.
    cfg.rk4=false;Network legacy(cfg);auto old=legacy.initial();
    const auto net=from_config(cfg);double prev=0;
    double max_p=0,max_v=0,max_q=0;
    const auto stats=integrate_config(cfg,duration,steps,Scheme::backward_euler,
        [&](const ImplicitState& s){
            if(s.time_s>prev)old=legacy.step(s.time_s,s.time_s-prev,old);
            prev=s.time_s;
            for(std::size_t i=0;i<cfg.nodes.size();++i){
                const auto& n=cfg.nodes[i];const double p=s.x.at(net.dof("P_"+n.name));
                max_p=std::max(max_p,std::abs(p-old.p.at(i)));
                near(p,old.p.at(i),2e-5,n.name+" pressure");
                if(n.activation!=Activation::junction&&n.activation!=Activation::pressure){
                    const double v=s.x.at(net.dof("V_"+n.name));
                    max_v=std::max(max_v,std::abs(v-old.v.at(i)));
                    near(v,old.v.at(i),2e-5,n.name+" volume");
                }
            }
            for(std::size_t j=0;j<cfg.branches.size();++j){
                const double q=s.x.at(net.dof("Q_"+canonical_branch(cfg.branches[j].name)));
                max_q=std::max(max_q,std::abs(q-old.q.at(j)));
                near(q,old.q.at(j),2e-4,cfg.branches[j].name+" flow");
            }
        },0);
    near(stats.max_volume_residual_ml,0,1e-7,"volume");
    near(static_cast<double>(stats.accepted_steps),static_cast<double>(steps),0,"steps");
    std::cout<<"BE compatibility: max P/V/Q differences "<<max_p<<' '<<max_v<<' '<<max_q<<'\n';
}
template<class F> void rejects(F f){
    bool ok=false;try{f();}catch(const std::invalid_argument&){ok=true;}
    if(!ok)throw std::runtime_error("Unsupported physics silently accepted");
}
int main(int argc,char** argv){
    if(argc!=2)throw std::runtime_error("Expected examples directory");
    const std::filesystem::path examples=argv[1];
    compare_be(load_config(examples/"mixed.yaml"),.8,800);
    compare_be(load_config(examples/"verified/regazzoni.yaml"),.2,800);
    const auto simple=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: inlet, P: 12}
 - {type: Junction, name: J, Qsource: 0.25}
 - {type: C, name: C, C: 3, Vinit: 6}
 - {type: R, name: Q_first, from: inlet, to: J, R: 1}
 - {type: R, name: next, from: J, to: C, R: 2}
 - {type: Pressure, name: outlet, P: 0}
 - {type: R, name: out, from: C, to: outlet, R: 4}
)YAML");
    compare_be(simple,1.,500);
    auto driven=simple;
    driven.boundaries.push_back({"J",BoundaryKind::flow,{{0,1},{.5,3},{1,1}}});
    rejects([&]{(void)from_config(driven);});
    auto fixed=simple;
    fixed.time_course=TimeCourse{.5,500,5,4};
    rejects([&]{(void)from_config(fixed);});
    auto substeps=simple;
    substeps.rk4=true;
    substeps.rk4_substeps=2;
    rejects([&]{(void)from_config(substeps);});
    auto stage=simple;
    stage.branches.back().stage_only_contact=true;
    rejects([&]{(void)from_config(stage);});
    auto forced=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: C, name: C, C: 2, Vinit: 3, Pext_amp: -2, Pext_period_s: 1}
 - {type: Pressure, name: sink, P: 3}
 - {type: R, name: out, from: C, to: sink, R: 4}
)YAML");
    rejects([&]{(void)from_config(forced);});
    rejects([&]{(void)from_config(load_config(examples/"cuff/cuff_wrist.yaml"));});
    auto cuff_branch=simple;
    cuff_branch.branches.front().cuff_resistor=true;
    rejects([&]{(void)from_config(cuff_branch);});
    rejects([&]{(void)from_config(load_config(examples/"ks_full.yaml"));});
    rejects([&]{(void)from_config(load_config(examples/"liang_biv.yaml"));});
    rejects([&]{(void)from_config(load_config(examples/"verified/shi_hose_2009.yaml"));});
    auto invalid=simple;invalid.branches[0].name="Q_next";
    rejects([&]{(void)from_config(invalid);});
    auto nonlinear=parse_yaml(R"YAML(hr: 60
integrator: rk4
modules:
 - {type: C, name: C, C: 4, beta: 0.02, Vinit: 11, V0: 10}
 - {type: Pressure, name: source, P: 2}
 - {type: R, name: R, from: source, to: C, R: 2}
)YAML");
    const auto net=from_config(nonlinear);
    const auto start=net.initial();
    near(start.x.at(net.dof("P_C")),-std::log1p(-.005)/.02,1e-10,"nonlinear pressure");
    std::cout<<"YAML/JSON bridge and fail-closed unsupported physics tests passed\n";
}
