#pragma once
#include <eoncardio0d/experimental/saltation.hpp>

namespace eon::cardio::experimental {
// Independent smooth/impact variational solver for ONE real constitutive
// leaflet law under constant positive pressure gradient, zero damping,
// vortex and flow-force coefficients. It is a reference building block,
// not a replacement for the production DAE or a general network tangent.
// Physical coordinates theta, omega and integrated flow. Parameters Kp,
// pressure drop, upper stop. Reference angle and flow coefficient fixed.
struct LeafletVariation {
    double kp=100.,dp=2.,stop=1.,reference=1.,cq=10.;
};
struct LeafletVariationResult {
    double hit_time=0.;
    Vector state;
    Matrix sensitivity;
    Vector event_time_derivative;
    bool impacted=false;
};
namespace leaflet_variation_detail {
struct State {Vector x;Matrix S;};
inline State plus(const State& a,const State& b,double h){
    State out=a;
    for(std::size_t i=0;i<out.x.size();++i){
        out.x[i]+=h*b.x[i];
        for(std::size_t j=0;j<out.S[i].size();++j)out.S[i][j]+=h*b.S[i][j];
    }
    return out;
}
inline double flow(const LeafletVariation& p,double theta){
    const double ratio=(1-std::cos(theta))/(1-std::cos(p.reference));
    return p.cq*ratio*ratio*std::sqrt(p.dp);
}
inline State rhs(const LeafletVariation& p,const State& s,bool seated){
    const double theta=s.x[0],w=s.x[1],q=flow(p,theta);
    const double denom=1-std::cos(p.reference);
    const double qtheta=2*p.cq*(1-std::cos(theta))*std::sin(theta)*std::sqrt(p.dp)/(denom*denom);
    State f{{seated?0.:w,seated?0.:p.kp*p.dp*std::cos(theta),q},Matrix(3,Vector(3,0.))};
    for(std::size_t j=0;j<3;++j){
        if(!seated){
            f.S[0][j]=s.S[1][j];
            f.S[1][j]=-p.kp*p.dp*std::sin(theta)*s.S[0][j]+
                (j==0?p.dp*std::cos(theta):j==1?p.kp*std::cos(theta):0.);
        }
        f.S[2][j]=qtheta*s.S[0][j]+(j==1?q/(2*p.dp):0.);
    }
    return f;
}
inline State rk4(const LeafletVariation& p,const State& s,double h,bool seated){
    const auto a=rhs(p,s,seated),b=rhs(p,plus(s,a,h/2),seated);
    const auto c=rhs(p,plus(s,b,h/2),seated),d=rhs(p,plus(s,c,h),seated);
    return plus(plus(plus(plus(s,a,h/6),b,h/3),c,h/3),d,h/6);
}
}
inline LeafletVariationResult integrate_leaflet_variation(const LeafletVariation& p,double end,double dt,double root_tol=1e-12){
    using namespace leaflet_variation_detail;
    if(!implicit_detail::finite({p.kp,p.dp,p.stop,p.reference,p.cq,end,dt,root_tol})||
       !(p.kp>0&&p.dp>0&&p.stop>0&&p.stop<=p.reference&&p.reference<=1.570796326794897&&
         p.cq>0&&end>0&&dt>0&&root_tol>0&&root_tol<dt/100&&end/dt<=2000000))
        throw std::invalid_argument("Invalid isolated leaflet variation");
    State s{Vector(3,0.),Matrix(3,Vector(3,0.))};
    LeafletVariationResult result;
    const auto count=static_cast<std::size_t>(std::ceil(end/dt));
    double time=0.;
    for(std::size_t i=1;i<=count;++i){
        const double target=end*static_cast<double>(i)/static_cast<double>(count),h=target-time;
        auto trial=rk4(p,s,h,result.impacted);
        if(!result.impacted&&trial.x[0]>=p.stop){
            double lo=0.,hi=h;
            while(hi-lo>root_tol){
                const double mid=lo+(hi-lo)/2;
                if(!(mid>lo&&mid<hi))break;
                if(rk4(p,s,mid,false).x[0]>=p.stop)hi=mid;else lo=mid;
            }
            auto before=rk4(p,s,hi,false);before.x[0]=p.stop;
            if(!(before.x[1]>0))throw SolveFailure("Nontransverse upper impact");
            State after=before;after.x[0]=p.stop;after.x[1]=0.;
            SaltationInput a;
            a.f_minus=rhs(p,before,false).x;a.f_plus=rhs(p,after,true).x;
            a.guard_x={1.,0.,0.};a.guard_parameter={0.,0.,-1.};
            a.reset_time=Vector(3,0.);
            a.reset_x={{0.,0.,0.},{0.,0.,0.},{0.,0.,1.}};
            a.reset_parameter=Matrix(3,Vector(3,0.));a.reset_parameter[0][2]=1.;
            const auto jump=apply_saltation(saltation(a),before.S);
            after.S=jump.sensitivity;result.event_time_derivative=jump.event_time_derivative;
            result.hit_time=time+hi;result.impacted=true;
            trial=rk4(p,after,h-hi,true);
        }
        if(!implicit_detail::finite(trial.x))throw SolveFailure("Nonfinite leaflet variation");
        for(const auto& row:trial.S)if(!implicit_detail::finite(row))throw SolveFailure("Nonfinite leaflet tangent");
        s=std::move(trial);time=target;
    }
    result.state=std::move(s.x);result.sensitivity=std::move(s.S);return result;
}
}
