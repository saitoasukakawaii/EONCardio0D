#include <eoncardio0d/experimental/coupled_impact.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace {
void near(double a,double b,double tol,const char* msg){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<msg<<": "<<a<<" vs "<<b<<" tol "<<tol<<'\n';
        throw std::runtime_error(msg);
    }
}
void require(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
}
void lower_impact(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 0}
 - {type: C, name: M, C: 2, Vinit: 4}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: M, CQ: 4, Kp: 40, Kf: 1, Kb: 0, Kv: 0, max_deg: 50, ref_deg: 75}
 - {type: R, name: outlet, from: M, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);auto initial=net.initial();
    const auto T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),V=net.dof("V_M"),
        Q=net.dof("Q_AV"),E=net.dof("external_net_ml");
    initial.modes[0]=HybridNetwork::Mode::free;
    initial.value.x[T]=.18;initial.value.x[W]=-3.;
    initial=HybridBETangent::consistent(net,initial).accepted;
    constexpr double end=.2;
    const std::vector<BEParameter> parameters{{BEParameterKind::leaflet_kp,"AV"},
        {BEParameterKind::prescribed_pressure,"A"},{BEParameterKind::resistance,"outlet"}};
    const auto z=HybridBETangent::coupled_impact(net,initial,end,parameters);
    require(z.accepted.events.front().kind=="lower_impact"&&z.guard_duration_rate<0.,
        "Native lower impact not exercised");
    const Vector p{.18,-3.,4.,40.,0.,3.};
    const auto reference=[&](const Vector& u){
        // Lower stop area is exactly zero: each accepted substep
        // has Q_AV=0. The storage drains through the outlet only.
        const auto volume=[&](double dt,double old){return old/(1+dt/(2*u[5]));};
        double l=0.,r=end;
        for(unsigned it=0;it<100;++it){
            const double t=(l+r)/2,v=volume(t,u[2]);
            const double w=(u[1]+t*u[3]*(u[4]-v/2))/(1+t);
            if(u[0]+t*w>0)l=t;else r=t;
        }
        const double t=(l+r)/2,v=volume(end-t,volume(t,u[2]));
        return Vector{t,v,0.,v-u[2],0.,u[2]-v};
    };
    const auto native=[&](const Vector& u){
        auto c=cfg;c.branches[0].kp=u[3];c.nodes[0].pext=u[4];c.branches[1].r=u[5];
        HybridNetwork n(c);auto s=initial;s.value.x[T]=u[0];s.value.x[W]=u[1];s.value.x[V]=u[2];
        s=HybridBETangent::consistent(n,s).accepted;
        const auto a=n.advance(s,end,1e-12,0);
        require(a.events.size()==1&&a.events[0].kind=="lower_impact"&&a.substeps==2,"Lower sequence changed");
        return Vector{a.events[0].t,a.state.value.x[V],a.state.value.x[Q],
            a.state.value.x[E],a.net_ml[0],a.net_ml[1]};
    };
    const auto base=reference(p),actual=native(p);
    for(std::size_t i=0;i<base.size();++i)near(base[i],actual[i],2e-7,"Lower independent BE solution");
    const std::vector<std::size_t> history{T,W,V};
    const Vector increments{1e-4,1e-3,1e-3,.02,1e-3,1e-3};
    double max_error=0.;
    for(std::size_t j=0;j<p.size();++j){
        const bool state=j<3;const auto c=state?history[j]:j-3;
        const Vector tangent{state?z.time_state[c]:z.time_parameter[c],
            state?z.state[V][c]:z.parameter[V][c],state?z.state[Q][c]:z.parameter[Q][c],
            state?z.state[E][c]:z.parameter[E][c],state?z.net_state[0][c]:z.net_parameter[0][c],
            state?z.net_state[1][c]:z.net_parameter[1][c]};
        near(tangent[1]-tangent[3],j==2?1.:0.,1e-9,"Lower tangent invariant");
        for(double scale:{1.,.5}){
            const double eps=increments[j]*scale;auto lo=p,hi=p;lo[j]-=eps;hi[j]+=eps;
            const auto a=reference(lo),b=reference(hi),l=native(lo),r=native(hi);
            for(std::size_t i=0;i<tangent.size();++i){
                const double x=tangent[i],f=(b[i]-a[i])/(2*eps),g=(r[i]-l[i])/(2*eps),s=1+std::abs(x);
                max_error=std::max({max_error,std::abs(x-f)/s,std::abs(x-g)/s});
                near(x,f,2e-5*s,"Lower reference tangent");
                near(x,g,3e-5*s,"Native lower tangent");
            }
        }
    }
    std::cout<<std::setprecision(17)<<"EON_COUPLED_LOWER_IMPACT duration_rate "<<z.guard_duration_rate
        <<" max_error "<<max_error<<'\n';
}

void upper_impact(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 10}
 - {type: C, name: M, C: 2, Vinit: 4}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: M, CQ: 4, Kp: 40, Kf: 1, Kb: 0, Kv: 0, max_deg: 50, ref_deg: 75}
 - {type: R, name: outlet, from: M, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);auto initial=net.initial();
    const auto T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),V=net.dof("V_M"),
        P=net.dof("P_M"),Q=net.dof("Q_AV"),O=net.dof("Q_outlet"),E=net.dof("external_net_ml");
    initial.modes[0]=HybridNetwork::Mode::free;
    initial.value.x[T]=.18;initial.value.x[W]=3.;
    initial=HybridBETangent::consistent(net,initial).accepted;
    const double end=.2,stop=cfg.branches[0].stop,ref=cfg.branches[0].reference;
    const std::vector<BEParameter> parameters{{BEParameterKind::leaflet_kp,"AV"},
        {BEParameterKind::prescribed_pressure,"A"},{BEParameterKind::resistance,"outlet"},
        {BEParameterKind::leaflet_upper_stop,"AV"}};
    const auto z=HybridBETangent::coupled_impact(net,initial,end,parameters);
    const Vector p{initial.value.x[T],initial.value.x[W],initial.value.x[V],40.,10.,3.,stop};
    const auto reference=[&](const Vector& u){
        // Independently eliminate the coupled reservoir/storage equations.
        // At theta=stop, Q=a*sqrt(PA-V/C), V=(Vold+h Q)/(1+h/(C R)).
        // Solve Q by scalar bisection, then solve the discrete guard.
        const double moved_stop=u[6];
        const double area=4*std::pow((1-std::cos(moved_stop))/(1-std::cos(ref)),2);
        const auto sub=[&](double dt,double old){
            const double D=1+dt/(2*u[5]);
            double l=0.,r=area*std::sqrt(u[4]);
            for(unsigned it=0;it<100;++it){
                const double q=(l+r)/2,v=(old+dt*q)/D;
                if(q*q<area*area*(u[4]-v/2))l=q;else r=q;
            }
            const double q=(l+r)/2,v=(old+dt*q)/D;
            return Vector{v,q,v/(2*u[5])};
        };
        double l=0.,r=end;
        for(unsigned it=0;it<100;++it){
            const double t=(l+r)/2;const auto s=sub(t,u[2]);
            const double w=(u[1]+t*u[3]*(u[4]-s[0]/2)*std::cos(moved_stop))/(1+t);
            if(u[0]+t*w<moved_stop)l=t;else r=t;
        }
        const double t=(l+r)/2;const auto a=sub(t,u[2]),b=sub(end-t,a[0]);
        return Vector{t,b[0],b[0]/2,b[1],b[2],b[0]-u[2],moved_stop,0.,
            t*a[1]+(end-t)*b[1],t*a[2]+(end-t)*b[2]};
    };
    const auto native=[&](const Vector& u){
        auto c=cfg;c.branches[0].kp=u[3];c.nodes[0].pext=u[4];c.branches[1].r=u[5];c.branches[0].stop=u[6];
        HybridNetwork n(c);auto s=initial;s.value.x[T]=u[0];s.value.x[W]=u[1];s.value.x[V]=u[2];
        s=HybridBETangent::consistent(n,s).accepted;
        const auto a=n.advance(s,end,1e-12,0);
        require(a.events.size()==1&&a.events[0].kind=="upper_impact"&&a.substeps==2,"Native event changed");
        const auto& x=a.state.value.x;
        return Vector{a.events[0].t,x[V],x[P],x[Q],x[O],x[E],x[T],x[W],a.net_ml[0],a.net_ml[1]};
    };
    const auto base=reference(p),actual=native(p);
    for(std::size_t i=0;i<base.size();++i)near(base[i],actual[i],2e-7,"Independent coupled BE solution");
    const std::vector<std::size_t> rows{V,P,Q,O,E,T,W};
    const std::vector<std::size_t> history{T,W,V};
    const Vector increments{1e-4,1e-3,1e-3,.02,1e-3,1e-3,1e-4};
    double max_ref=0.,max_native=0.;
    for(std::size_t j=0;j<p.size();++j){
        const bool state=j<3;const auto c=state?history[j]:j-3;
        Vector tangent{state?z.time_state[c]:z.time_parameter[c]};
        for(auto i:rows)tangent.push_back(state?z.state[i][c]:z.parameter[i][c]);
        for(std::size_t i=0;i<2;++i)tangent.push_back(state?z.net_state[i][c]:z.net_parameter[i][c]);
        const double ledger=tangent[1]-tangent[5];
        near(ledger,j==2?1.:0.,1e-9,"Tangent invariant");
        for(double scale:{1.,.5}){
            const double eps=increments[j]*scale;auto lo=p,hi=p;lo[j]-=eps;hi[j]+=eps;
            const auto a=reference(lo),b=reference(hi),l=native(lo),r=native(hi);
            for(std::size_t i=0;i<tangent.size();++i){
                const double x=tangent[i],f=(b[i]-a[i])/(2*eps),g=(r[i]-l[i])/(2*eps),s=1+std::abs(x);
                max_ref=std::max(max_ref,std::abs(x-f)/s);
                max_native=std::max(max_native,std::abs(x-g)/s);
                near(x,f,2e-5*s,"Coupled independent impact tangent");
                near(x,g,3e-5*s,"Native impact tangent");
            }
        }
    }
    require(std::abs(z.time_parameter[0])>1e-6&&std::abs(z.parameter[V][0])>1e-7,"Missing coupled event sensitivity");
    near(z.parameter[T][3],1.,1e-12,"Moving upper-stop reset derivative");
    near(z.parameter[W][3],0.,1e-12,"Moving upper-stop reset velocity derivative");
    require(std::abs(z.root_defect)<1e-7,"Guard closure");
    bool rejected=false;
    try{(void)HybridBETangent::coupled_impact(net,initial,.001,parameters);}
    catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted missing event");
    std::cout<<std::setprecision(17)<<"EON_COUPLED_IMPACT duration_rate "<<z.guard_duration_rate
        <<" max_ref "<<max_ref<<" max_native "<<max_native<<'\n';
}

int main(){upper_impact();lower_impact();}
