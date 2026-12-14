#include <eoncardio0d/experimental/native_trajectory.hpp>
#include <iomanip>
#include <iostream>
#include <numeric>

using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace {
void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
void near(double a,double b,double tol,const char* msg){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<msg<<": "<<a<<" vs "<<b<<" tol "<<tol<<'\n';
        throw std::runtime_error(msg);
    }
}
// Independent scalar model: first a zero-area impact followed by held
// contact, then a pressure crossing and a free-mode remainder.
Vector reference(const Vector& p){
    const double V0=p[0],kp=p[1],PA=p[2],R=p[3],first=.2,end=1.5;
    const double theta0=.18,w0=-3.,kf=1.,ref=75.*3.14159265358979323846/180.;
    const auto volume=[&](double h,double old){return old/(1+h/R);};
    const auto guard=[&](double h){
        const double w=(w0+h*kp*(PA-volume(h,V0)))/(1+h*kf);
        return theta0+h*w;
    };
    double l=0.,r=first;
    require(guard(l)>0&&guard(r)<0,"Independent impact bracket");
    for(unsigned i=0;i<100;++i){const double h=(l+r)/2;if(guard(h)>0)l=h;else r=h;}
    const double impact=(l+r)/2,v1=volume(first-impact,volume(impact,V0));
    const double release=first+R*(v1/PA-1.),k=end-release;
    require(release>first&&k>0,"Independent release bracket");
    const auto flow=[&](double theta,double v){
        const double a=(1-std::cos(theta))/(1-std::cos(ref));
        return 4*a*a*std::sqrt(std::max(0.,PA-v));
    };
    const auto free_volume=[&](double theta){
        double lo=0.,hi=PA;
        for(unsigned i=0;i<100;++i){
            const double v=(lo+hi)/2;
            if(v-PA-k*(flow(theta,v)-v/R)<0)lo=v;else hi=v;
        }
        return (lo+hi)/2;
    };
    l=0.;r=50.*3.14159265358979323846/180.;
    for(unsigned i=0;i<100;++i){
        const double theta=(l+r)/2,v=free_volume(theta);
        const double f=theta-k*k*kp*(PA-v)*std::cos(theta)/(1+k*kf);
        if(f<0)l=theta;else r=theta;
    }
    const double theta=(l+r)/2,v=free_volume(theta),q=flow(theta,v);
    const double in=k*q,out1=V0-v1,out2=v1-PA+k*v/R;
    near(v-V0,in-out1-out2,1e-12,"Independent signed ledger");
    return {impact,release,v,theta,theta/k,q,in,out1+out2,v1,out1,out2};
}
void hybrid_chain(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 1}
 - {type: C, name: M, C: 1, Vinit: 2}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: M, CQ: 4, Kp: 2, Kf: 1, Kb: 0, Kv: 0, max_deg: 50, ref_deg: 75}
 - {type: R, name: outlet, from: M, to: B, R: 1}
)YAML");
    const std::vector<NativeRequest> grid{
        {.2,NativeRequestKind::impact,"AV","lower_impact"},
        {1.5,NativeRequestKind::lower_release,"AV","lower_release"}};
    const std::vector<BEParameter> parameters{
        {BEParameterKind::leaflet_kp,"AV"},{BEParameterKind::prescribed_pressure,"A"},
        {BEParameterKind::resistance,"outlet"}};
    HybridNetwork net(cfg);
    const auto V=net.dof("V_M"),T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),
        Q=net.dof("Q_AV"),E=net.dof("external_net_ml");
    const auto init=[&](const HybridNetwork& n,double v){
        auto s=n.initial();s.modes[0]=HybridNetwork::Mode::free;
        s.value.x[V]=v;s.value.x[T]=.18;s.value.x[W]=-3.;
        return HybridBETangent::consistent(n,s).accepted;
    };
    const Vector p{2.,2.,1.,1.};
    const auto s=init(net,p[0]);
    const auto t=native_trajectory(net,s,grid,parameters,1e-12);
    const auto n=t.coordinates.size();
    require(t.events.size()==2&&t.steps.size()==2,"Native two-request event count");
    const auto extract=[&](const NativeTrajectory& a){
        const auto& x=a.final.value.x;
        return Vector{a.events[0].event.t,a.events[1].event.t,x[V],x[T],x[W],x[Q],
            a.net_ml[0],a.net_ml[1],a.steps[0].accepted.state.value.x[V],
            a.steps[0].accepted.net_ml[1],a.steps[1].accepted.net_ml[1]};
    };
    const auto native=[&](const Vector& u){
        auto c=cfg;c.nodes[1].vinit=u[0];c.branches[0].kp=u[1];
        c.nodes[0].pext=u[2];c.branches[1].r=u[3];
        HybridNetwork h(c);const auto z=init(h,u[0]);
        const auto a=h.advance(z,.2,1e-12,0),b=h.advance(a.state,1.5,1e-12,0);
        require(a.events.size()==1&&a.events[0].kind=="lower_impact"&&
                b.events.size()==1&&b.events[0].kind=="lower_release",
                "Perturbed native event order changed");
        const auto& x=b.state.value.x;
        return Vector{a.events[0].t,b.events[0].t,x[V],x[T],x[W],x[Q],
            a.net_ml[0]+b.net_ml[0],a.net_ml[1]+b.net_ml[1],
            a.state.value.x[V],a.net_ml[1],b.net_ml[1]};
    };
    const auto expected=reference(p),actual=extract(t),raw=native(p);
    for(std::size_t i=0;i<actual.size();++i){
        near(actual[i],expected[i],3e-7,"Independent two-event trajectory");
        near(actual[i],raw[i],3e-7,"Native two-event replay");
    }
    Vector terminal(n);terminal[V]=.7;terminal[T]=-.3;
    std::vector<NativeStepObjective> obj(2,{Vector(n),Vector(2),0.});
    obj[0].endpoint[V]=.2;obj[0].transport[1]=.4;obj[0].event_time=.5;
    obj[1].transport[0]=.6;obj[1].transport[1]=-.1;obj[1].event_time=-.8;
    const auto g=native_adjoint(t,terminal,obj);
    const auto objective=[](const Vector& x){
        return .7*x[2]-.3*x[3]+.2*x[8]+.4*x[9]+.5*x[0]+.6*x[6]-.1*x[10]-.8*x[1];
    };
    const std::vector<NativeObservation> obs{
        {NativeObservationKind::endpoint,V,1.1,.2},
        {NativeObservationKind::signed_transport,0,.02,.03},
        {NativeObservationKind::event_time,1,.8,.1}};
    const auto inv=native_least_squares(t,obs,{p[1],p[2],p[3]});
    const auto loss=[](const Vector& x){
        const double a=(x[2]-1.1)/.2,b=(x[6]-.02)/.03,c=(x[1]-.8)/.1;
        return .5*(a*a+b*b+c*c);
    };
    double max_error=0.;
    for(std::size_t j=0;j<p.size();++j){
        const bool state=j==0;const std::size_t col=state?V:j-1;
        const Vector tangent{
            state?t.events[0].initial[col]:t.events[0].parameter[col],
            state?t.events[1].initial[col]:t.events[1].parameter[col],
            state?t.state[V][col]:t.parameter[V][col],
            state?t.state[T][col]:t.parameter[T][col],
            state?t.state[W][col]:t.parameter[W][col],
            state?t.state[Q][col]:t.parameter[Q][col],
            state?t.net_state[0][col]:t.net_parameter[0][col],
            state?t.net_state[1][col]:t.net_parameter[1][col]};
        near(tangent[2]-(state?t.state[E][col]:t.parameter[E][col]),state?1.:0.,1e-8,
            "Composed differentiated inventory");
        for(double eps:{1e-4,5e-5}){
            auto lo=p,hi=p;lo[j]-=eps;hi[j]+=eps;
            const auto a=reference(lo),b=reference(hi),l=native(lo),r=native(hi);
            for(std::size_t i=0;i<tangent.size();++i){
                const double f=(b[i]-a[i])/(2*eps),v=(r[i]-l[i])/(2*eps);
                const double scale=1+std::abs(tangent[i]);
                near(tangent[i],f,5e-5*scale,"Independent composed tangent");
                near(tangent[i],v,7e-5*scale,"Native composed tangent");
                max_error=std::max(max_error,std::abs(tangent[i]-f)/scale);
            }
            const double adj=state?g.initial[col]:g.parameter[col];
            near(adj,(objective(b)-objective(a))/(2*eps),7e-5*(1+std::abs(adj)),"Discrete adjoint");
            if(!state){
                const double grad=inv.gradient[col];
                near(grad,p[j]*(loss(b)-loss(a))/(2*eps),1e-4*(1+std::abs(grad)),"Log-parameter inverse gradient");
            }
        }
    }
    bool rejected=false;auto wrong=grid;wrong[0].event="upper_impact";
    try{(void)native_trajectory(net,s,wrong,parameters,1e-12);}
    catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted changed event signature");
    std::cout<<std::setprecision(17)<<"EON_NATIVE_CHAIN impact "<<actual[0]<<" release "<<actual[1]
        <<" max_ref "<<max_error<<'\n';
}
void fixed_phase(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 10}
 - {type: C, name: M, C: 2, Vinit: 12}
 - {type: Pressure, name: B, P: 0}
 - {type: R, name: inlet, from: A, to: M, R: 2}
 - {type: R, name: outlet, from: M, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);
    const auto initial=net.initial();
    const auto V=net.dof("V_M"),n=net.names().size();
    const std::vector<NativeRequest> grid{{.2,NativeRequestKind::smooth,"",""},
        {.5,NativeRequestKind::smooth,"",""},{1.,NativeRequestKind::smooth,"",""}};
    const std::vector<BEParameter> pars{{BEParameterKind::resistance,"inlet"},
        {BEParameterKind::prescribed_pressure,"A"}};
    const auto t=native_trajectory(net,initial,grid,pars);
    Matrix basis(n,Vector(1)),left(1,Vector(n));basis[V][0]=1.;left[0][V]=1.;
    const auto p=native_period_map(t,1.,basis,left);
    double exact=1.;
    for(double h:{.2,.3,.5})exact/=1+h*(1./2+1./3)/2;
    near(p.monodromy[0][0],exact,1e-10,"Independent fixed-phase multiplier");
    const auto f=native_floquet(p);
    require(f.exact_spectrum&&f.verdict==NativeFloquet::Verdict::stable,"Stable scalar phase map");
    near(f.spectral_radius,exact,1e-10,"Scalar Floquet radius");
    const auto S=native_periodic_parameter(p);
    near(S[0][0],-2.4,1e-9,"Fixed point R derivative");
    near(S[0][1],1.2,1e-9,"Fixed point pressure derivative");
    NativePeriodMap pair;pair.monodromy={{.5,-.5},{.5,.5}};
    const auto z=native_floquet(pair);
    near(z.spectral_radius,std::sqrt(.5),1e-12,"Complex multiplier pair");
    pair.monodromy={{2.,0.},{0.,.5}};
    require(native_floquet(pair).verdict==NativeFloquet::Verdict::unstable,"Unstable multiplier");
    pair.monodromy={{1.,0.,0.},{0.,.2,0.},{0.,0.,.3}};
    require(!native_floquet(pair).exact_spectrum&&native_floquet(pair).verdict==NativeFloquet::Verdict::inconclusive,
        "Invented high-dimensional spectral verdict");
    bool rejected=false;auto bad=t;bad.final.value.x[V]+=.01;
    try{(void)native_period_map(bad,1.,basis,left);}catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted open orbit");
    std::cout<<std::setprecision(17)<<"EON_NATIVE_PHASE multiplier "<<exact<<'\n';
}
}
int main(){hybrid_chain();fixed_phase();}
