#pragma once
#include <eoncardio0d/experimental/hybrid_be_tangent.hpp>

namespace eon::cardio::experimental {

struct DiscreteLeafletImpact {
    HybridNetwork::Advance accepted;
    // Ordered coordinates: initial angle, initial angular velocity,
    // Kp, prescribed pressure difference (vary upstream pressure),
    // upper stop angle. Previous and final absolute times are fixed.
    std::vector<std::string> directions;
    Vector event_time,preimpact_velocity,post_angle,post_velocity,post_flow,net;
    double root_duration=0.,guard_rate=0.,root_defect=0.;
};

// Exact derivative of the finite-step BE guard equation for a restricted
// *native* two-reservoir, one-leaflet, zero-damping upper impact.
// Deliberately not the continuous saltation or a derivative of bisection
// rounding. The nominal native event is localized to root_tol and
// checked against the ideal discrete residual root.
inline DiscreteLeafletImpact discrete_upper_impact(const Config& cfg,
        const HybridNetwork::State& history,double end,double root_tol=1e-11){
    if(cfg.nodes.size()!=2||cfg.branches.size()!=1||!cfg.hearts.empty()||
       !cfg.diaphragms.empty()||!cfg.coronary.empty()||
       !std::isfinite(root_tol)||root_tol<=0||root_tol>1e-9||
       !std::isfinite(end)||end<=history.value.time_s)
        throw std::invalid_argument("Unsupported isolated impact topology or time controls");
    for(const auto& n:cfg.nodes)if(n.activation!=Activation::pressure)
        throw std::invalid_argument("Impact reference requires pressure reservoirs");
    const auto& b=cfg.branches[0];
    if(b.valve||b.dynamic_valve||b.bed||b.cq<=0||b.kp<=0||
       b.kf!=0||b.kb!=0||b.kv!=0||b.r!=0||b.l!=0||b.k!=0||
       !implicit_detail::finite({b.cq,b.kp,b.stop,b.reference})||
       !(b.stop<1.5707963267948966&&b.reference>=b.stop))
        throw std::invalid_argument("Unsupported isolated impact constitutive law");
    HybridNetwork net(cfg);
    const auto initial=HybridBETangent::consistent(net,history).accepted;
    const auto T=net.dof("Theta_rad_"+canonical_branch(b.name)),
        W=net.dof("Omega_rad_s_"+canonical_branch(b.name)),
        Q=net.dof("Q_"+canonical_branch(b.name)),
        A=net.dof("P_"+b.from),B=net.dof("P_"+b.to);
    const double th=initial.value.x[T],w=initial.value.x[W],
        dp=initial.value.x[A]-initial.value.x[B],stop=b.stop,kp=b.kp;
    const double gap=stop-th,acc=kp*dp*std::cos(stop),H=end-initial.value.time_s;
    if(!(w>0&&dp>1e-6&&gap>1e-8&&acc>1e-8))
        throw SolveFailure("Impact is not a transverse monotone upper collision");
    // At an upper-root BE step, theta=stop and omega=w+tau*acc.
    // g=th+tau*w+tau^2*acc-stop=0. Stable positive quadratic root.
    const double disc=std::sqrt(w*w+4*acc*gap);
    const double tau=2*gap/(w+disc),d=w+2*tau*acc;
    if(!implicit_detail::finite({disc,tau,d})||
       !(tau>10*root_tol&&H-tau>10*root_tol&&d>1e-8))
        throw SolveFailure("Unresolved or out-of-horizon discrete impact");
    auto accepted=net.advance(initial,end,root_tol,0);
    if(accepted.events.size()!=1||accepted.substeps!=2||
       accepted.events[0].kind!="upper_impact"||accepted.events[0].branch!=b.name||
       accepted.state.modes.size()!=1||accepted.state.modes[0]!=HybridNetwork::Mode::upper)
        throw SolveFailure("Native isolated impact sequence changed");
    const auto& e=accepted.events[0];
    const double native_tau=e.t-initial.value.time_s;
    if(!(e.lo<=e.t&&e.t<=e.hi&&e.hi-e.lo<=1.01*root_tol)||
       std::abs(native_tau-tau)>3*root_tol+1e-10||
       std::abs(e.before-(w+tau*acc))>1e-7||
       std::abs(e.after)>1e-10)
        throw SolveFailure("Native BE guard or reset disagrees with discrete equation");
    // Flow at both accepted endpoints equals the clamped upper-stop flow:
    // I=tau*Qstop+(H-tau)*Qstop. Event duration terms cancel exactly.
    const double den=1-std::cos(b.reference),r=(1-std::cos(stop))/den;
    const double q=b.cq*r*r*std::sqrt(dp);
    const double q_stop=2*b.cq*r*std::sin(stop)*std::sqrt(dp)/den;
    const double q_dp=q/(2*dp);
    if(std::abs(accepted.net_ml[0]-H*q)>1e-7||
       std::abs(accepted.state.value.x[T]-stop)>1e-10||
       std::abs(accepted.state.value.x[W])>1e-10||
       std::abs(accepted.state.value.x[Q]-q)>1e-7)
        throw SolveFailure("Native impact endpoint or transport mismatch");
    DiscreteLeafletImpact out;
    out.directions={"initial_theta","initial_omega","Kp","pressure_difference","upper_stop"};
    out.root_duration=tau;out.guard_rate=d;
    out.root_defect=th+tau*w+tau*tau*acc-stop;
    const Vector da{0.,0.,dp*std::cos(stop),kp*std::cos(stop),-kp*dp*std::sin(stop)};
    out.event_time.resize(5);out.preimpact_velocity.resize(5);
    out.post_angle={0.,0.,0.,0.,1.};out.post_velocity=Vector(5,0.);
    out.post_flow={0.,0.,0.,q_dp,q_stop};out.net=out.post_flow;
    for(std::size_t j=0;j<5;++j){
        const double thp=j==0?1.:0.,wp=j==1?1.:0.,sp=j==4?1.:0.;
        out.event_time[j]=(sp-thp-tau*wp-tau*tau*da[j])/d;
        out.preimpact_velocity[j]=wp+acc*out.event_time[j]+tau*da[j];
        out.net[j]*=H;
    }
    for(const auto* v:{&out.event_time,&out.preimpact_velocity,&out.post_angle,
                       &out.post_velocity,&out.post_flow,&out.net})
        if(!implicit_detail::finite(*v))throw SolveFailure("Nonfinite discrete impact derivative");
    out.accepted=std::move(accepted);
    return out;
}
}
