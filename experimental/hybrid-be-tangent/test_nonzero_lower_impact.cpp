#include <eoncardio0d/experimental/coupled_impact.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using namespace eon::cardio;
using namespace eon::cardio::experimental;

namespace {
void require(bool ok,const char* message){
    if(!ok)throw std::runtime_error(message);
}
void near(double a,double b,double tol,const char* message){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<message<<": "<<a<<" vs "<<b<<" tol "<<tol<<'\n';
        throw std::runtime_error(message);
    }
}
}

int main(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 0}
 - {type: C, name: M, C: 2, Vinit: 4}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: M, CQ: 4, Kp: 40, Kf: 1, Kb: 0, Kv: 0, min_deg: 30, max_deg: 50, ref_deg: 75}
 - {type: R, name: outlet, from: M, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);
    auto initial=net.initial();
    const auto T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),
        V=net.dof("V_M"),P=net.dof("P_M"),Q=net.dof("Q_AV"),
        O=net.dof("Q_outlet"),E=net.dof("external_net_ml");
    initial.modes[0]=HybridNetwork::Mode::free;
    initial.value.x[T]=.70;
    initial.value.x[W]=-3.;
    initial=HybridBETangent::consistent(net,initial).accepted;
    constexpr double end=.2;
    const double stop=cfg.branches[0].min_angle,ref=cfg.branches[0].reference;
    const double area=4*std::pow((1-std::cos(stop))/(1-std::cos(ref)),2);
    require(area>0&&area<1,"Expected nonzero, smooth lower-stop area");
    const std::vector<BEParameter> parameters{
        {BEParameterKind::leaflet_kp,"AV"},
        {BEParameterKind::prescribed_pressure,"A"},
        {BEParameterKind::resistance,"outlet"}};
    const Vector p{initial.value.x[T],initial.value.x[W],initial.value.x[V],40.,0.,3.};

    // Independent scalar elimination: no production residual, Jacobian,
    // consistent initializer, event localizer, or integrator in this reference.
    // At fixed lower angle and reverse dp, q=-z:
    // D=1+h/(C R), V=(Vold-h*z)/D,
    // z^2 + area^2*h/(C D)*z - area^2*(Vold/(C D)-PA)=0.
    // Use a cancellation-safe positive root and bisect the discrete guard.
    const auto reference=[&](const Vector& u){
        const auto sub=[&](double h,double old){
            const double D=1+h/(2*u[5]);
            const double B=area*area*h/(2*D);
            const double C=area*area*(old/(2*D)-u[4]);
            require(C>0,"Reference left reverse-flow chart");
            const double z=2*C/(B+std::sqrt(B*B+4*C));
            const double v=(old-h*z)/D;
            return Vector{v,-z,v/(2*u[5])};
        };
        const auto guard=[&](double h){
            const auto s=sub(h,u[2]);
            const double w=(u[1]+h*u[3]*(u[4]-s[0]/2)*std::cos(stop))/(1+h);
            return u[0]+h*w-stop;
        };
        double l=0.,r=end;
        require(guard(l)>0&&guard(r)<0,"Independent impact bracket missing");
        for(unsigned i=0;i<100;++i){
            const double h=(l+r)/2;
            if(guard(h)>0)l=h;else r=h;
        }
        const double t=(l+r)/2;
        const auto a=sub(t,u[2]),b=sub(end-t,a[0]);
        const double in=t*a[1]+(end-t)*b[1],out=t*a[2]+(end-t)*b[2];
        near(b[0]-u[2],in-out,1e-12,"Independent signed volume balance");
        return Vector{t,b[0],b[0]/2,b[1],b[2],b[0]-u[2],stop,0.,in,out};
    };
    const auto native=[&](const Vector& u){
        auto c=cfg;
        c.branches[0].kp=u[3];c.nodes[0].pext=u[4];c.branches[1].r=u[5];
        HybridNetwork n(c);
        auto s=initial;
        s.value.x[T]=u[0];s.value.x[W]=u[1];s.value.x[V]=u[2];
        s=HybridBETangent::consistent(n,s).accepted;
        const auto a=n.advance(s,end,1e-12,0);
        require(a.events.size()==1&&a.events[0].kind=="lower_impact"&&a.substeps==2,
            "Native lower-impact sequence changed");
        require(a.state.modes.front()==HybridNetwork::Mode::lower,"Contact not sustained");
        const auto& x=a.state.value.x;
        return Vector{a.events[0].t,x[V],x[P],x[Q],x[O],x[E],x[T],x[W],a.net_ml[0],a.net_ml[1]};
    };
    const auto base=reference(p),actual=native(p);
    for(std::size_t i=0;i<base.size();++i)near(base[i],actual[i],2e-7,"Independent reverse-flow endpoint");
    require(actual[3]<-1e-3&&actual[8]<-1e-4&&actual[9]>0,
        "Nonzero reverse transport not exercised");
    const auto z=HybridBETangent::coupled_impact(net,initial,end,parameters);
    require(z.accepted.events.size()==1&&z.accepted.events.front().kind=="lower_impact"
        &&z.guard_duration_rate<0,"Expected transverse lower impact");
    const std::vector<std::size_t> rows{V,P,Q,O,E,T,W},history{T,W,V};
    const Vector increments{1e-4,1e-3,1e-3,.02,1e-3,1e-3};
    double max_ref=0.,max_native=0.;
    for(std::size_t j=0;j<p.size();++j){
        const bool state=j<3;
        const auto c=state?history[j]:j-3;
        Vector tangent{state?z.time_state[c]:z.time_parameter[c]};
        for(auto i:rows)tangent.push_back(state?z.state[i][c]:z.parameter[i][c]);
        for(std::size_t i=0;i<2;++i)tangent.push_back(state?z.net_state[i][c]:z.net_parameter[i][c]);
        near(tangent[1]-tangent[5],j==2?1.:0.,1e-9,"Storage/ledger tangent");
        near(tangent[5],tangent[8]-tangent[9],1e-9,"Signed transport tangent");
        near(tangent[6],0.,1e-12,"Fixed lower-stop angle derivative");
        near(tangent[7],0.,1e-12,"Fixed lower-stop velocity derivative");
        for(double scale:{1.,.5}){
            const double eps=increments[j]*scale;
            auto lo=p,hi=p;lo[j]-=eps;hi[j]+=eps;
            const auto a=reference(lo),b=reference(hi),l=native(lo),r=native(hi);
            for(std::size_t i=0;i<tangent.size();++i){
                const double x=tangent[i],f=(b[i]-a[i])/(2*eps),g=(r[i]-l[i])/(2*eps),s=1+std::abs(x);
                max_ref=std::max(max_ref,std::abs(x-f)/s);
                max_native=std::max(max_native,std::abs(x-g)/s);
                near(x,f,2e-5*s,"Independent nonzero lower-stop tangent");
                near(x,g,3e-5*s,"Native nonzero lower-stop tangent");
            }
        }
    }
    std::cout<<std::setprecision(17)<<"EON_NONZERO_LOWER_IMPACT t "<<actual[0]
        <<" q "<<actual[3]<<" transport "<<actual[8]<<" max_ref "<<max_ref
        <<" max_native "<<max_native<<'\n';
}
