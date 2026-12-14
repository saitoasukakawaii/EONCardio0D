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
void require(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
void circuit(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 10}
 - {type: C, name: M, C: 2, Vinit: 8}
 - {type: Pressure, name: B, P: 0}
 - {type: RL, name: inlet, from: A, to: M, R: 2, L: 1.5, Qinit: 1}
 - {type: R, name: outlet, from: M, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);const auto s=net.initial();
    constexpr double h=.02,C=2.,R1=2.,R2=3.,L=1.5;
    const auto z=HybridBETangent::linearize(net,s,h,{{BEParameterKind::resistance,"inlet"},
        {BEParameterKind::prescribed_pressure,"A"}});
    const auto V=net.dof("V_M"),Q=net.dof("Q_inlet"),P=net.dof("P_M"),
        O=net.dof("Q_outlet"),E=net.dof("external_net_ml");
    // Independent two-by-two closed form, not native residual assembly.
    const double a=1+h/(C*R2),b=-h,c=h/C,d=L+h*R1,det=a*d-b*c;
    const auto solve=[&](double f,double g){return Vector{(d*f-b*g)/det,(a*g-c*f)/det};};
    const auto exact=solve(8.,L+h*10.);
    near(z.accepted.state.value.x[V],exact[0],1e-9,"BE volume");
    near(z.accepted.state.value.x[Q],exact[1],1e-9,"BE inertial flow");
    const auto check=[&](const Matrix& X,const Matrix& I,const Matrix& rate,std::size_t k,
                         const Vector& e,double old_v,double old_q,double old_ledger){
        near(X[V][k],e[0],1e-10,"Volume tangent");
        near(X[Q][k],e[1],1e-10,"Inertial tangent");
        near(X[P][k],e[0]/C,1e-10,"Algebraic pressure tangent");
        near(X[O][k],e[0]/(C*R2),1e-10,"Algebraic flow tangent");
        near(I[0][k],h*e[1],1e-10,"Inlet integral tangent");
        near(I[1][k],h*e[0]/(C*R2),1e-10,"Outlet integral tangent");
        near(rate[V][k],(e[0]-old_v)/h,1e-9,"Volume rate tangent");
        near(rate[Q][k],(e[1]-old_q)/h,1e-9,"Flow rate tangent");
        near(X[V][k]-X[E][k],old_v-old_ledger,1e-10,"Tangent inventory ledger");
    };
    check(z.state,z.net_state,z.rate_state,V,solve(1.,0.),1.,0.,0.);
    check(z.state,z.net_state,z.rate_state,Q,solve(0.,L),0.,1.,0.);
    check(z.state,z.net_state,z.rate_state,E,solve(0.,0.),0.,0.,1.);
    check(z.parameter,z.net_parameter,z.rate_parameter,0,solve(0.,-h*exact[1]),0.,0.,0.);
    check(z.parameter,z.net_parameter,z.rate_parameter,1,solve(0.,h),0.,0.,0.);
    for(const auto& row:z.state)near(row[P],0.,0.,"Algebraic history is not independent");
    // Actual native perturbations of R at a fixed previous state.
    for(double eps:{1e-3,1e-4}){
        auto lo=cfg,hi=cfg;lo.branches[0].r-=eps;hi.branches[0].r+=eps;
        const auto l=HybridNetwork(lo).advance(s,h),r=HybridNetwork(hi).advance(s,h);
        for(std::size_t i=0;i<net.names().size();++i)
            near(z.parameter[i][0],(r.state.value.x[i]-l.state.value.x[i])/(2*eps),2e-8,"Native R difference");
    }
    std::cout<<std::setprecision(17)<<"EON_NATIVE_BE_CIRCUIT dQ_dR "<<z.parameter[Q][0]<<'\n';
}
void leaflet(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 2}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: B, CQ: 10, Kp: 100, Kf: 0, Kb: 0, Kv: 0, max_deg: 60, ref_deg: 75}
)YAML");
    HybridNetwork net(cfg);const auto initial=net.initial();
    auto s=initial;
    for(unsigned i=1;i<=25;++i)s=net.advance(s,.001*static_cast<double>(i)).state;
    const double end=.028,h=end-s.value.time_s;
    const auto z=HybridBETangent::linearize(net,s,end,{{BEParameterKind::leaflet_kp,"AV"},
        {BEParameterKind::prescribed_pressure,"A"}});
    const auto T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),Q=net.dof("Q_AV");
    const double th=z.accepted.state.value.x[T],dp=2.,kp=100.;
    // Independent implicit scalar BE equation theta-theta0-h*omega0
    // -h^2*Kp*dp*cos(theta)=0.
    near(th-s.value.x[T]-h*s.value.x[W]-h*h*kp*dp*std::cos(th),0.,1e-10,"Native angle root");
    const double den=1+h*h*kp*dp*std::sin(th);
    const double dth=h*h*dp*std::cos(th)/den;
    const double ref=cfg.branches[0].reference,r=(1-std::cos(th))/(1-std::cos(ref));
    const double dq=20*r*std::sin(th)*std::sqrt(dp)/(1-std::cos(ref));
    near(z.parameter[T][0],dth,1e-10,"Kp angle tangent");
    near(z.parameter[W][0],dth/h,1e-10,"Kp angular rate tangent");
    near(z.parameter[Q][0],dq*dth,1e-10,"Kp flow tangent");
    near(z.net_parameter[0][0],h*dq*dth,1e-12,"Kp integrated flow tangent");
    near(z.state[T][T],1/den,1e-10,"Initial angle tangent");
    near(z.state[T][W],h/den,1e-10,"Initial angular velocity tangent");
    near(z.parameter[T][1],h*h*kp*std::cos(th)/den,1e-10,"Pressure angle tangent");
    for(double eps:{.01,.001}){
        auto lo=cfg,hi=cfg;lo.branches[0].kp-=eps;hi.branches[0].kp+=eps;
        const auto l=HybridNetwork(lo).advance(s,end),r0=HybridNetwork(hi).advance(s,end);
        require(l.events.empty()&&r0.events.empty(),"Perturbed event sequence");
        for(std::size_t i=0;i<net.names().size();++i)
            near(z.parameter[i][0],(r0.state.value.x[i]-l.state.value.x[i])/(2*eps),2e-8,"Native Kp difference");
    }
    bool rejected=false;
    try{(void)HybridBETangent::linearize(net,initial,.001);}catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted nonsmooth initial lower stop");
    rejected=false;
    try{(void)HybridBETangent::linearize(net,s,.2);}catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted event-crossing interval");
    rejected=false;
    try{(void)HybridBETangent::linearize(net,s,end,{{BEParameterKind::resistance,"AV"}});}
    catch(const std::invalid_argument&){rejected=true;}
    require(rejected,"Accepted nonexistent leaflet resistance");
    std::cout<<std::setprecision(17)<<"EON_NATIVE_BE_LEAFLET dTheta_dKp "<<z.parameter[T][0]
        <<" dI_dKp "<<z.net_parameter[0][0]<<'\n';
}
void unsupported(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 2}
 - {type: Pressure, name: B, P: 0}
 - {type: Valve, name: D, from: A, to: B, R: 2, L: 1, Qinit: 1}
)YAML");
    HybridNetwork net(cfg);bool rejected=false;
    try{(void)HybridBETangent::linearize(net,net.initial(),.001);}
    catch(const std::invalid_argument&){rejected=true;}
    require(rejected,"Accepted unsupported diode active set");
}
}
int main(){circuit();leaflet();unsupported();}
