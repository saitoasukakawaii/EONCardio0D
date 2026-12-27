// Numerical probes of one chamber, not a reconstruction of a circulation.
#include <eoncardio0d/experimental/hydraulic_step.hpp>
#include <algorithm>
#include <iomanip>
#include <iostream>

namespace {
using namespace eon::cardio::experimental::hydraulic;
constexpr double mm=133.322;
const double omega=2*std::acos(-1.);
struct Case {
    Properties fluid;
    double k, bias, amplitude;
};
Case identify(const std::string& id) {
    if(id=="block") return {{.01,1.,.01,2.2e9,.005,1.4},1.2e-12,0.,3500.};
    if(id=="s2v") return {{.044,.07,.01,2.2e9,.005,1.4},1e-6,8000.,1500.};
    if(id=="s2a") return {{.092,.06,.01,2.2e9,.005,1.4},1.4e-5,800.,160.};
    throw std::invalid_argument("unknown set");
}

struct Probe {
    Case p;
    Chamber c{p.fluid};
    State x0{p.bias,p.k*p.bias};
    Coefficients initial{c.coefficients(x0)};
    double capacitance=initial.fluid_m3_pa+initial.wall_m2*p.k;
    double load=capacitance/.12;
    double source=omega*capacitance*p.amplitude;
    double fast_s=initial.fluid_m3_pa/(load+initial.wall_m2*p.k/p.fluid.relaxation_s);
};

void describe(const Probe& z) {
    const auto m=z.c.linearize(z.p.bias,z.p.k);
    std::cout<<"volume_ml,bias_mmhg,cf_ml_mmhg,cw_ml_mmhg,rw_mmhg_s_ml,"
               "load_mmhg_s_ml,source_ml_s,fast_s\n"
             <<m.reference_ml<<','<<m.bias_mmhg<<','<<m.fluid_ml_mmhg<<','<<m.wall_ml_mmhg
             <<','<<m.resistance_mmhg_s_ml<<','<<1/(z.load*mm*1e6)<<','<<z.source*1e6
             <<','<<z.fast_s<<'\n';
}

void nonlinear(const Probe& z,const std::string& mode,int n,bool graded) {
    const auto& p=z.p;
    const bool free=mode=="flow", varying=mode=="modulated", startup=mode=="start";
    const int divisor=mode=="full"?1:mode=="half"?2:mode=="quarter"?4:0;
    if(!free && !varying && !startup && !divisor)
        throw std::invalid_argument("unknown probe");
    const int count=divisor ? 4*n : n;
    const double h=(startup ? 12*z.fast_s : 1.)/n;
    const auto bc=[&](double t) {
        const double k=p.k*(varying ? 1+.12*(1-std::cos(omega*t)) : 1.);
        const double input=z.source*(startup ? 1. : std::sin(omega*t)/std::max(1,divisor));
        return Port{k,input,free ? 0. : z.load,p.bias};
    };
    State x=z.x0;
    Transport total{};
    double defect=0;
    unsigned max_iterations=0, substeps=0;
    std::cout<<"t_s,p_mmhg,extension_um,geometry_ml,source_ml,outlet_ml,liquid_ml,wall_ml,"
               "path_ml,defect_ml,iterations,substeps\n";
    for(int i=0;i<=count;++i) {
        const double t=i*h;
        if(!divisor || i>=count-n) {
            const auto v=z.c.coefficients(x);
            std::cout<<t<<','<<x.pressure_pa/mm<<','<<x.extension_m*1e6<<','<<v.volume_m3*1e6
                     <<','<<total.source_m3*1e6<<','<<total.outlet_m3*1e6
                     <<','<<total.liquid_m3*1e6<<','<<total.wall_m3*1e6
                     <<','<<total.path_m3*1e6<<','<<defect*1e6<<','<<max_iterations
                     <<','<<substeps<<'\n';
        }
        if(i==count) break;
        const auto y=graded && i==0 ? step_after_change(z.c,x,t,h,bc) : step(z.c,x,t,h,bc);
        substeps+=y.substeps;
        x=y.state;
        const auto& q=y.transport;
        total.source_m3+=q.source_m3;
        total.outlet_m3+=q.outlet_m3;
        total.liquid_m3+=q.liquid_m3;
        total.wall_m3+=q.wall_m3;
        total.path_m3+=q.path_m3;
        defect=std::max({defect,std::abs(q.residual_m3()),std::abs(total.residual_m3())});
        max_iterations=std::max(max_iterations,y.iterations);
    }
}

void linear(const Probe& z,int n) {
    using namespace eon::cardio;
    const auto m=z.c.linearize(z.p.bias,z.p.k);
    const auto e=m.elements("port","lag","wall");
    Node ref;
    ref.name="reference";
    ref.pext=m.bias_mmhg;
    ref.activation=Activation::pressure;
    Branch outlet;
    outlet.name="outlet";
    outlet.from=e.port.name;
    outlet.to=ref.name;
    outlet.r=1/(z.load*mm*1e6);
    Config cfg;
    cfg.hr=60;
    cfg.steps_per_cycle=n;
    cfg.nodes={e.port,e.wall,ref};
    cfg.branches={e.dashpot,outlet};
    PeriodicBoundary bc{e.port.name,BoundaryKind::injection,{}};
    const double h=1./n;
    for(int i=0;i<=n;i++)
        bc.samples.push_back({i*h,i==n ? 0. : 1e6*z.source*std::sin(omega*(i*h))});
    cfg.boundaries={bc};
    const Network net(cfg);
    auto a=net.initial();
    double total=0, error=0;
    std::cout<<"t_s,p_mmhg,filtered_mmhg,storage_ml,wall_ml_s,load_ml_s,defect_ml\n";
    for(int i=1;i<=4*n;i++) {
        a=net.step(i*h,h,a);
        total+=h*(bc.samples.at(static_cast<std::size_t>(i%n)).value-a.q.at(1));
        error=std::max(error,std::abs(a.v[0]+a.v[1]-m.reference_ml-total));
        if(i>=3*n)
            std::cout<<i*h<<','<<a.p[0]<<','<<a.p[1]<<','<<a.v[0]+a.v[1]<<','
                     <<a.q[0]<<','<<a.q[1]<<','<<error<<'\n';
    }
}
}

int main(int argc,char** argv) try {
    const bool graded=argc==5 && std::string(argv[4])=="graded";
    if(argc!=4 && !graded) throw std::invalid_argument(
        "usage: eon-rosalia2021 block|s2v|s2a "
        "parameters|flow|modulated|start|linear|full|half|quarter 256|512|1024|2048|4096|8192 [graded]");
    const Probe z{identify(argv[1])};
    const std::string mode=argv[2], grid=argv[3];
    const int n=grid=="256"?256:grid=="512"?512:grid=="1024"?1024:grid=="2048"?2048:
                grid=="4096"?4096:grid=="8192"?8192:0;
    if(!n) throw std::invalid_argument("unknown grid");
    if(graded && (mode=="linear" || mode=="parameters"))
        throw std::invalid_argument("graded startup requires nonlinear integration");
    std::cout<<std::setprecision(17);
    if(mode=="parameters") describe(z);
    else if(mode=="linear") linear(z,n);
    else nonlinear(z,mode,n,graded);
    if(!std::cout) throw std::runtime_error("output failed");
    return 0;
} catch(const std::exception& e) {
    std::cerr<<"rosalia2021: "<<e.what()<<'\n';
    return 2;
}
