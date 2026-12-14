#include <eoncardio0d/experimental/hybrid_adjoint.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio::experimental;
namespace {
void check(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
void near(double a,double b,double tol,const char* msg){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<msg<<": "<<a<<" vs "<<b<<'\n';
        throw std::runtime_error(msg);
    }
}
struct Exact {Vector state,times;};
// Independent closed-form two-guard trajectory. No saltation, forward
// chain, adjoint or event solver calls in this reference.
Exact exact(const Vector& u){
    const double x=u[0],y=u[1],p=u[2],v0=2+p,w0=.4-.1*p,v1=1.3-.2*p,w1=-.3+.4*p;
    const double t1=(1+.1*p-x)/(v0-.1);
    const double X=x+v0*t1,Y=y+w0*t1;
    const double x1=.2*X+.05*t1+.1*p,y1=1.2*Y+.3*X+.02*p;
    const double t2=(.8+.05*p-x1+v1*t1)/(v1+.07);
    const double U=x1+v1*(t2-t1),V=y1+w1*(t2-t1);
    const double x2=.4*U-.02*t2+.2*p,y2=.7*V-.25*U+.04*t2-.1*p;
    check(t1>0&&t2>t1&&t2<1.4,"Reference event sequence changed");
    return {{x2+(.5+.3*p)*(1.4-t2),y2+(.2+.2*p)*(1.4-t2)},{t1,t2}};
}
HybridDerivativeStage smooth(double dt,double vx,double vy){
    return {{{1.,0.},{0.,1.}},{{dt*vx},{dt*vy}},{},{}};
}
std::vector<HybridDerivativeStage> stages(const Vector& u){
    const auto q=exact(u);const double p=u[2],t1=q.times[0],t2=q.times[1];
    SaltationInput a;
    a.f_minus={2+p,.4-.1*p};a.f_plus={1.3-.2*p,-.3+.4*p};
    a.guard_x={1.,0.};a.guard_time=-.1;a.guard_parameter={-.1};
    a.reset_x={{.2,0.},{.3,1.2}};a.reset_time={.05,0.};a.reset_parameter={{.1},{.02}};
    SaltationInput b;
    b.f_minus=a.f_plus;b.f_plus={.5+.3*p,.2+.2*p};
    b.guard_x={1.,0.};b.guard_time=.07;b.guard_parameter={-.05};
    b.reset_x={{.4,0.},{-.25,.7}};b.reset_time={-.02,.04};b.reset_parameter={{.2},{-.1}};
    return {smooth(t1,1.,-.1),event_stage(saltation(a)),
            smooth(t2-t1,-.2,.4),event_stage(saltation(b)),smooth(1.4-t2,.3,.2)};
}
double objective(const Vector& u){
    const auto q=exact(u);
    return .7*q.state[0]-1.1*q.state[1]+.4*q.times[0]-.8*q.times[1]+.3*u[2];
}
void two_events(){
    const Vector u{.2,.3,.2},terminal{.7,-1.1},weights{.4,-.8};
    const auto z=stages(u);
    const auto f=hybrid_chain(z);
    const auto a=hybrid_adjoint(z,terminal,{.3},weights);
    check(f.event_initial.size()==2&&f.event_parameter.size()==2,"Missing event derivatives");
    double max_error=0.;
    for(std::size_t j=0;j<u.size();++j){
        const bool initial=j<2;
        const auto k=initial?j:j-2;
        const double gradient=initial?a.initial[k]:a.parameter[k];
        double contracted=initial?0.:.3;
        for(std::size_t i=0;i<2;++i){
            contracted+=terminal[i]*(initial?f.state[i][k]:f.parameter[i][k]);
            contracted+=weights[i]*(initial?f.event_initial[i][k]:f.event_parameter[i][k]);
        }
        near(gradient,contracted,1e-12,"Forward/reverse contraction");
        for(double h:{1e-5,1e-6}){
            auto lo=u,hi=u;lo[j]-=h;hi[j]+=h;
            const auto l=exact(lo),r=exact(hi);
            for(std::size_t i=0;i<2;++i){
                near(initial?f.state[i][k]:f.parameter[i][k],(r.state[i]-l.state[i])/(2*h),2e-8,"Terminal tangent");
                near(initial?f.event_initial[i][k]:f.event_parameter[i][k],(r.times[i]-l.times[i])/(2*h),2e-8,"Event tangent");
            }
            const double fd=(objective(hi)-objective(lo))/(2*h);
            near(gradient,fd,2e-8,"Independent objective derivative");
            max_error=std::max(max_error,std::abs(gradient-fd));
        }
    }
    std::cout<<std::setprecision(17)<<"EON_HYBRID_ADJOINT two_events max_gradient_error "<<max_error<<'\n';
}
void boundaries(){
    const std::vector<HybridDerivativeStage> rank_zero{{{{0.}},{{}},{1.},{}}};
    const auto f=hybrid_chain(rank_zero);
    const auto a=hybrid_adjoint(rank_zero,{2.},{},{3.});
    near(f.state[0][0],0.,0.,"Rank-deficient reset");
    near(a.initial[0],3.,0.,"Event objective through rank-deficient reset");
    check(a.parameter.empty(),"Zero parameter dimension");
    const std::vector<HybridDerivativeStage> no_event{{{{2.}},{{4.}},{},{}}};
    const auto b=hybrid_adjoint(no_event,{3.},{5.},{});
    near(b.initial[0],6.,0.,"Smooth transpose");
    near(b.parameter[0],17.,0.,"Direct gradient");
    bool rejected=false;
    try{(void)hybrid_adjoint(no_event,{3.},{5.},{1.});}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Accepted incorrect event weights");
    auto bad=no_event;bad[0].state[0].push_back(1.);
    rejected=false;
    try{(void)hybrid_chain(bad);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Accepted inconsistent dimensions");
    bad=no_event;bad[0].state[0][0]=std::numeric_limits<double>::infinity();
    rejected=false;
    try{(void)hybrid_chain(bad);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Accepted nonfinite input");
    const auto huge=std::numeric_limits<double>::max();
    const std::vector<HybridDerivativeStage> overflow{{{{huge}},{{}},{},{}},{{{2.}},{{}},{},{}}};
    rejected=false;
    try{(void)hybrid_chain(overflow);}catch(const SolveFailure&){rejected=true;}
    check(rejected,"Accepted overflow");
}
}
int main(){two_events();boundaries();}
