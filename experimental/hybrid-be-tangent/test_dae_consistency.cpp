#include <eoncardio0d/experimental/hybrid_be_tangent.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace {
void near(double a,double b,double tol,const char* msg){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<msg<<": "<<a<<" vs "<<b<<'\n';
        throw std::runtime_error(msg);
    }
}
// The default solver tolerance is a scaled residual tolerance, not a
// 1e-10 bound on every physical state/rate. Tighten the reference solves
// (including perturbed trials) without changing production defaults or
// relaxing any of the analytical derivative assertions.
NewtonOptions reference_options(){
    NewtonOptions options;
    options.scaled_residual_tolerance=1e-13;
    return options;
}
void circuit(){
    const auto options=reference_options();
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 10}
 - {type: C, name: M, C: 2, Vinit: 8}
 - {type: Pressure, name: B, P: 0}
 - {type: RL, name: inlet, from: A, to: M, R: 2, L: 1.5, Qinit: 1}
 - {type: R, name: outlet, from: M, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);
    const auto s=net.initial(0.,options);
    const std::vector<BEParameter> ps{{BEParameterKind::resistance,"inlet"},
        {BEParameterKind::prescribed_pressure,"A"},{BEParameterKind::resistance,"outlet"}};
    const auto r=HybridBETangent::consistent(net,s,ps,options);
    const auto V=net.dof("V_M"),Q=net.dof("Q_inlet"),P=net.dof("P_M"),O=net.dof("Q_outlet"),
        E=net.dof("external_net_ml"),A=net.dof("P_A");
    // Independent algebraic solution: P=V/C, O=P/Ro,
    // Vdot=Q-O, Qdot=(PA-P-Ri*Q)/L, Edot=Vdot.
    near(r.accepted.value.x[P],4.,1e-10,"Consistent pressure");
    near(r.accepted.value.x[O],4./3.,1e-10,"Consistent outlet flow");
    near(r.accepted.value.xdot[Q],8./3.,1e-10,"Consistent inertial rate");
    near(r.state[P][V],.5,1e-12,"Pressure history");
    near(r.state[O][V],1./6.,1e-12,"Outlet history");
    near(r.rate_state[V][V],-1./6.,1e-12,"Volume rate");
    near(r.rate_state[V][Q],1.,1e-12,"Inflow history");
    near(r.rate_state[Q][V],-1./3.,1e-12,"Momentum volume");
    near(r.rate_state[Q][Q],-4./3.,1e-12,"Momentum flow");
    near(r.rate_parameter[Q][0],-2./3.,1e-12,"Resistance rate");
    near(r.parameter[A][1],1.,1e-12,"Pressure parameter");
    near(r.rate_parameter[Q][1],2./3.,1e-12,"Pressure rate");
    near(r.parameter[O][2],-4./9.,1e-12,"Outlet resistance");
    near(r.rate_parameter[V][2],4./9.,1e-12,"Volume parameter rate");
    for(std::size_t k=0;k<net.names().size();++k){
        near(r.rate_state[V][k]-r.rate_state[E][k],0.,1e-12,"History ledger");
        near(r.state[k][P],0.,0.,"No independent algebraic history");
    }
    for(std::size_t k=0;k<ps.size();++k)
        near(r.rate_parameter[V][k]-r.rate_parameter[E][k],0.,1e-12,"Parameter ledger");
    // Independent finite differences of native initialization with changed
    // prescribed pressure or R; history values remain fixed in Config.
    for(std::size_t k=0;k<ps.size();++k)for(double h:{1e-3,1e-4}){
        auto lo=cfg,hi=cfg;
        if(k==1){lo.nodes[0].pext-=h;hi.nodes[0].pext+=h;}
        else{const std::size_t b=k==0?0u:1u;lo.branches[b].r-=h;hi.branches[b].r+=h;}
        const auto l=HybridNetwork(lo).initial(0.,options),u=HybridNetwork(hi).initial(0.,options);
        for(std::size_t i=0;i<net.names().size();++i){
            near(r.parameter[i][k],(u.value.x[i]-l.value.x[i])/(2*h),1e-7,"Native initial state derivative");
            near(r.rate_parameter[i][k],(u.value.xdot[i]-l.value.xdot[i])/(2*h),1e-7,"Native initial rate derivative");
        }
    }
    // Carry the consistent initial derivative into the next actual BE step.
    const auto step=HybridBETangent::linearize(net,r.accepted,.02,ps,options);
    auto lo=cfg,hi=cfg;const double h=1e-4;lo.nodes[0].pext-=h;hi.nodes[0].pext+=h;
    HybridNetwork nl(lo),nh(hi);
    const auto l=nl.advance(nl.initial(0.,options),.02,1e-10,0,options),
        u=nh.advance(nh.initial(0.,options),.02,1e-10,0,options);
    for(std::size_t i=0;i<net.names().size();++i){
        double total=step.parameter[i][1];
        for(std::size_t k=0;k<net.names().size();++k)total+=step.state[i][k]*r.parameter[k][1];
        near(total,(u.state.value.x[i]-l.state.value.x[i])/(2*h),1e-7,"Initialized BE parameter tangent");
    }
    std::cout<<"EON_DAE_CONSISTENCY circuit passed\n";
}
void leaflet(){
    const auto options=reference_options();
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 2}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: B, CQ: 10, Kp: 100, Kf: 0, Kb: 0, Kv: 0, max_deg: 60, ref_deg: 75}
)YAML");
    HybridNetwork net(cfg);auto s=net.initial(0.,options);
    bool rejected=false;
    try{(void)HybridBETangent::consistent(net,s,{},options);}catch(const SolveFailure&){rejected=true;}
    if(!rejected)throw std::runtime_error("Boundary remap accepted");
    for(unsigned i=1;i<=25;++i)s=net.advance(s,.001*static_cast<double>(i)).state;
    const auto r=HybridBETangent::consistent(net,s,{{BEParameterKind::leaflet_kp,"AV"}},options);
    const auto T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),Q=net.dof("Q_AV");
    const double th=s.value.x[T],dp=2.;
    near(r.accepted.value.x[T],th,0.,"History angle retained");
    near(r.accepted.value.xdot[W],200*std::cos(th),1e-8,"Consistent torque");
    near(r.rate_state[W][T],-200*std::sin(th),1e-10,"Torque angle derivative");
    near(r.rate_state[T][W],1.,1e-12,"Angle rate derivative");
    near(r.rate_parameter[W][0],dp*std::cos(th),1e-12,"Kp torque derivative");
    near(r.parameter[Q][0],0.,1e-12,"Fixed angle flow independent of Kp");
    std::cout<<"EON_DAE_CONSISTENCY leaflet passed\n";
}
}
int main(){circuit();leaflet();}
