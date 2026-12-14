#include <eoncardio0d/experimental/leaflet_variation.hpp>
#include <eoncardio0d/experimental/event_sensitivity.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void check(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
void near(double x,double y,double limit,const char* msg){
    if(!std::isfinite(x)||std::abs(x-y)>limit){
        std::cerr<<std::setprecision(17)<<msg<<" "<<x<<" vs "<<y<<" tol "<<limit<<'\n';throw std::runtime_error(msg);}
}
void moving_wall(){
    // Exact ballistic flight with a moving wall g=x-c*t-a=0 and
    // restitution e. Reset R=(a+c*t,(1+e)c-e*v). Independent terminal
    // solution provides nonzero time/parameter saltation checks.
    const double gravity=9.81,c=.2,h=1.2,v=.4,a=.1,e=.6,end=.8;
    const auto hit=[&](double x,double w,double offset){
        return ((w-c)+std::sqrt((w-c)*(w-c)+2*gravity*(x-offset)))/gravity;
    };
    const auto terminal=[&](double x,double w,double offset,double restitution){
        const double t=hit(x,w,offset),vm=w-gravity*t,vp=(1+restitution)*c-restitution*vm,d=end-t;
        return Vector{offset+c*t+vp*d-.5*gravity*d*d,vp-gravity*d};
    };
    const double t=hit(h,v,a),vm=v-gravity*t,vp=(1+e)*c-e*vm;
    SaltationInput in;
    in.f_minus={vm,-gravity};in.f_plus={vp,-gravity};
    in.guard_x={1.,0.};in.guard_time=-c;in.guard_parameter={0.,0.,-1.,0.};
    in.reset_x={{0.,0.},{0.,-e}};in.reset_time={c,0.};
    in.reset_parameter={{0.,0.,1.,0.},{0.,0.,0.,c-vm}};
    const Matrix incoming{{1.,t,0.,0.},{0.,1.,0.,0.}};
    const auto z=apply_saltation(saltation(in),incoming);
    double err=0.;
    Vector p{h,v,a,e};
    for(std::size_t j=0;j<p.size();++j){
        auto lo=p,hi=p;lo[j]-=1e-6;hi[j]+=1e-6;
        const auto l=terminal(lo[0],lo[1],lo[2],lo[3]),u=terminal(hi[0],hi[1],hi[2],hi[3]);
        const double x=z.sensitivity[0][j]+(end-t)*z.sensitivity[1][j],w=z.sensitivity[1][j];
        const double tx=(hit(hi[0],hi[1],hi[2])-hit(lo[0],lo[1],lo[2]))/2e-6;
        near(z.event_time_derivative[j],tx,2e-9,"Moving-wall event time derivative");
        near(x,(u[0]-l[0])/2e-6,2e-8,"Moving-wall position tangent");
        near(w,(u[1]-l[1])/2e-6,2e-8,"Moving-wall velocity tangent");
        err=std::max({err,std::abs(x-(u[0]-l[0])/2e-6),std::abs(w-(u[1]-l[1])/2e-6)});
    }
    in.guard_time=-vm;bool rejected=false;
    try{(void)saltation(in);}catch(const SolveFailure&){rejected=true;}
    check(rejected,"Grazing saltation accepted");
    std::cout<<std::setprecision(17)<<"EON_SALTATION_MOVING_WALL error "<<err<<'\n';
}
void leaflet(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 2}
 - {type: Pressure, name: D, P: 0}
 - {type: Leaflet, name: AV, from: P, to: D, CQ: 10, Kp: 100, Kf: 0, Kb: 0, Kv: 0, max_deg: 60, ref_deg: 75}
)YAML");
    LeafletVariation p{100,2,cfg.branches[0].stop,cfg.branches[0].reference,10};
    constexpr double end=.2;
    const auto z=integrate_leaflet_variation(p,end,.0002);
    const auto refined=integrate_leaflet_variation(p,end,.0001);
    check(z.impacted&&refined.impacted,"Actual upper impact not exercised");
    // Independent quadrature of energy integral and flow, no calls to
    // either native event solver or variational RHS.
    constexpr unsigned N=8192;const double umax=std::sqrt(p.stop),du=umax/static_cast<double>(N);
    const auto q=[&](double th){
        const double a=(1-std::cos(th))/(1-std::cos(p.reference));return p.cq*a*a*std::sqrt(p.dp);
    };
    double hit=0.,pre=0.;
    for(unsigned i=0;i<=N;++i){
        const double u=static_cast<double>(i)*du,th=u*u;
        const double f=i==0?2/std::sqrt(2*p.kp*p.dp):2*u/std::sqrt(2*p.kp*p.dp*std::sin(th));
        const double w=(i==0||i==N)?1.:i%2?4.:2.;
        hit+=w*f;pre+=w*f*q(th);
    }
    hit*=du/3;pre*=du/3;const double Q=q(p.stop);
    const Vector exact_t{-hit/(2*p.kp),-hit/(2*p.dp),1/std::sqrt(2*p.kp*p.dp*std::sin(p.stop))};
    // For stop derivative the boundary terms Q*t_stop cancel; only
    // the changed postimpact steady flow contributes.
    const double qtheta=2*p.cq*(1-std::cos(p.stop))*std::sin(p.stop)*std::sqrt(p.dp)/
        std::pow(1-std::cos(p.reference),2);
    const Vector exact_I{(Q*hit-pre)/(2*p.kp),Q*end/(2*p.dp),qtheta*(end-hit)};
    near(z.hit_time,hit,1e-9,"Independent hit quadrature");
    near(z.state[2],pre+Q*(end-hit),1e-9,"Independent transport quadrature");
    for(std::size_t j=0;j<3;++j){
        near(z.event_time_derivative[j],exact_t[j],1e-8,"Energy-integral event tangent");
        near(z.sensitivity[2][j],exact_I[j],1e-8,"Energy-integral transport tangent");
        near(z.sensitivity[2][j],refined.sensitivity[2][j],1e-8,"Variational refinement");
        near(z.sensitivity[0][j],j==2?1.:0.,1e-12,"Seated angle derivative");
        near(z.sensitivity[1][j],0.,1e-12,"Seated angular velocity derivative");
    }
    // Compare the same continuous derivative with ACTUAL production BE
    // trials, not the reference integrator's own finite differences.
    const auto native=[&](const LeafletVariation& x,double h){
        auto c=cfg;c.branches[0].kp=x.kp;c.nodes[0].pext=x.dp;c.branches[0].stop=x.stop;
        HybridNetwork n(c);auto s=n.initial();double integral=0.,root=-1.;
        const auto steps=static_cast<std::size_t>(std::ceil(end/h));
        for(std::size_t i=1;i<=steps;++i){
            const auto b=n.advance(s,end*static_cast<double>(i)/static_cast<double>(steps),1e-11);
            for(const auto& event:b.events){check(root<0&&event.kind=="upper_impact","Unexpected native event");root=event.t;}
            integral+=b.net_ml[0];s=b.state;
        }
        check(root>0,"Missing native impact");return Vector{root,integral};
    };
    double max_relative=0.;
    for(std::size_t j=0;j<3;++j){
        auto lo=p,hi=p;const double h=j==0?.5:j==1?.01:.001;
        if(j==0){lo.kp-=h;hi.kp+=h;}else if(j==1){lo.dp-=h;hi.dp+=h;}else{lo.stop-=h;hi.stop+=h;}
        const auto l=native(lo,.0001),u=native(hi,.0001);
        const double dt=(u[0]-l[0])/(2*h),dI=(u[1]-l[1])/(2*h);
        const double et=std::abs(dt-exact_t[j])/std::abs(exact_t[j]);
        const double ei=std::abs(dI-exact_I[j])/std::abs(exact_I[j]);
        max_relative=std::max({max_relative,et,ei});
        check(et<.04&&ei<.04,"Native BE tangent convergence screen");
    }
    std::cout<<std::setprecision(17)<<"EON_LEAFLET_VARIATION hit "<<hit<<" dT_dKp "<<z.event_time_derivative[0]
             <<" dI_dKp "<<z.sensitivity[2][0]<<" dI_dStop "<<z.sensitivity[2][2]
             <<" native_max_relative "<<max_relative<<'\n';
}
int main(){moving_wall();leaflet();}
