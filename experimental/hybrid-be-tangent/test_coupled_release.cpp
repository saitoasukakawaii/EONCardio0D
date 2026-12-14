#include <eoncardio0d/experimental/coupled_release.hpp>
#include <algorithm>
#include <cmath>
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
Vector reference(const Vector& u,double end){
    const double tau=u[3]*(u[0]/u[2]-1.),k=end-tau;
    if(!(tau>0&&k>0))throw std::runtime_error("Reference release outside horizon");
    const double v0=u[2],kp=u[1],R=u[3],cq=4.,kf=1.,ref=75.*3.14159265358979323846/180.;
    const auto volume=[&](double theta){
        const double ratio=(1-std::cos(theta))/(1-std::cos(ref)),area=cq*ratio*ratio;
        double lo=0.,hi=v0;
        for(unsigned i=0;i<120;++i){
            const double v=(lo+hi)/2.,q=area*std::sqrt(std::max(0.,v0-v));
            const double f=v-v0-k*(q-v/R);
            if(f<0.)lo=v;else hi=v;
        }
        return (lo+hi)/2.;
    };
    double lo=0.,hi=50.*3.14159265358979323846/180.;
    for(unsigned i=0;i<120;++i){
        const double theta=(lo+hi)/2.,v=volume(theta);
        const double f=theta-k*k*kp*(v0-v)*std::cos(theta)/(1+k*kf);
        if(f<0.)lo=theta;else hi=theta;
    }
    const double theta=(lo+hi)/2.,v=volume(theta);
    const double ratio=(1-std::cos(theta))/(1-std::cos(ref)),area=cq*ratio*ratio;
    const double q=area*std::sqrt(std::max(0.,v0-v)),out=v/R,omega=theta/k;
    return {tau,v,v,q,out,v-u[0],theta,omega,k*q,tau*v0/R+k*out};
}
void lower_release(){
    const auto cfg0=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 1}
 - {type: C, name: M, C: 1, Vinit: 2}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: M, CQ: 4, Kp: 2, Kf: 1, Kb: 0, Kv: 0, max_deg: 50, ref_deg: 75}
 - {type: R, name: outlet, from: M, to: B, R: 1}
)YAML");
    constexpr double end=1.5;
    HybridNetwork net(cfg0);const auto initial=net.initial();
    require(initial.modes.size()==1&&initial.modes[0]==HybridNetwork::Mode::lower,
        "Expected sustained initial lower contact");
    const auto V=net.dof("V_M"),P=net.dof("P_M"),Q=net.dof("Q_AV"),
        O=net.dof("Q_outlet"),E=net.dof("external_net_ml"),
        T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV");
    const std::vector<BEParameter> parameters{{BEParameterKind::leaflet_kp,"AV"},
        {BEParameterKind::prescribed_pressure,"A"},{BEParameterKind::resistance,"outlet"}};
    const auto z=HybridBETangent::coupled_release(net,initial,end,parameters,1e-12);
    require(z.accepted.events.size()==1&&z.accepted.events[0].kind=="lower_release"&&
        z.accepted.substeps==2&&z.accepted.state.modes[0]==HybridNetwork::Mode::free,
        "Native lower release not exercised");
    require(z.guard_duration_rate>0.&&std::abs(z.root_defect)<1e-6,
        "Lower release guard is not transverse");
    const Vector p{2.,2.,1.,1.};
    const auto base=reference(p,end),actual=[&](){
        const auto& x=z.accepted.state.value.x;
        return Vector{z.accepted.events[0].t,x[V],x[P],x[Q],x[O],x[E],x[T],x[W],
            z.accepted.net_ml[0],z.accepted.net_ml[1]};
    }();
    for(std::size_t i=0;i<base.size();++i)near(base[i],actual[i],3e-7,"Independent lower-release BE solution");
    const std::vector<std::size_t> state_columns{V};
    const Vector increments{1e-4,1e-4,1e-4,1e-4};
    double max_ref=0.,max_native=0.;
    for(std::size_t j=0;j<p.size();++j){
        const bool state=j==0;const auto c=state?state_columns[0]:j-1;
        const Vector tangent{state?z.time_state[c]:z.time_parameter[c],
            state?z.state[V][c]:z.parameter[V][c],state?z.state[P][c]:z.parameter[P][c],
            state?z.state[Q][c]:z.parameter[Q][c],state?z.state[O][c]:z.parameter[O][c],
            state?z.state[E][c]:z.parameter[E][c],state?z.state[T][c]:z.parameter[T][c],
            state?z.state[W][c]:z.parameter[W][c],
            state?z.net_state[0][c]:z.net_parameter[0][c],
            state?z.net_state[1][c]:z.net_parameter[1][c]};
        near(tangent[1]-tangent[5],state?1.:0.,1e-9,"Lower-release inventory tangent");
        for(double scale:{1.,.5}){
            const double eps=increments[j]*scale;auto lo=p,hi=p;lo[j]-=eps;hi[j]+=eps;
            const auto a=reference(lo,end),b=reference(hi,end);
            const auto native=[&](const Vector& u){
                auto c0=cfg0;c0.nodes[1].vinit=u[0];c0.branches[0].kp=u[1];
                c0.nodes[0].pext=u[2];c0.branches[1].r=u[3];
                HybridNetwork n(c0);const auto s=n.initial();const auto r=n.advance(s,end,1e-12,0);
                require(r.events.size()==1&&r.events[0].kind=="lower_release"&&r.substeps==2,
                    "Perturbed native release sequence changed");
                const auto& x=r.state.value.x;
                return Vector{r.events[0].t,x[V],x[P],x[Q],x[O],x[E],x[T],x[W],r.net_ml[0],r.net_ml[1]};
            };
            const auto l=native(lo),r=native(hi);
            for(std::size_t i=0;i<tangent.size();++i){
                const double x=tangent[i],f=(b[i]-a[i])/(2*eps),g=(r[i]-l[i])/(2*eps),s=1+std::abs(x);
                max_ref=std::max(max_ref,std::abs(x-f)/s);
                max_native=std::max(max_native,std::abs(x-g)/s);
                near(x,f,3e-5*s,"Independent lower-release tangent");
                near(x,g,5e-5*s,"Native lower-release tangent");
            }
        }
    }
    require(std::abs(z.time_parameter[0])<1e-8,"Kp must not move zero-pressure release time");
    require(std::abs(z.time_parameter[1]+2.)<1e-5,"Prescribed-pressure release-time derivative");
    require(std::abs(z.time_parameter[2]-1.)<1e-5,"Resistance release-time derivative");
    std::cout<<std::setprecision(17)<<"EON_COUPLED_LOWER_RELEASE guard_rate "<<z.guard_duration_rate
        <<" max_ref "<<max_ref<<" max_native "<<max_native<<'\n';
}
}
int main(){lower_release();}
