#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void check(bool b,const char* s){if(!b)throw std::runtime_error(s);}
void near(double a,double b,double tol,const char* s){if(!std::isfinite(a)||std::abs(a-b)>tol){
    std::cerr<<std::setprecision(17)<<s<<" "<<a<<" vs "<<b<<" tol "<<tol<<'\n';throw std::runtime_error(s);}}
int main(){
    constexpr double pa=HybridFeedbackNetwork::pressure_pa_per_mmhg();
    auto rc=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: S, P: 10}
 - {type: C, name: A, C: 2, Vinit: 1}
 - {type: R, name: feed, from: S, to: A, R: 3}
)YAML");
    HybridFeedbackControls c;c.control_dt=.125;c.max_dt=.005;
    HybridFeedbackNetwork n(rc,{},c);Matrix j;
    n.advance_ports(0,.125,{"S"},{10*pa},&j);
    check(j.size()==1&&j[0].size()==1,"RC tangent absent");
    const double exact=2e-6/pa*(1-std::pow(1+.005/6.,-25));
    near(j[0][0],exact,1e-18,"Independent analytic BE RC");
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: P, P: 80}
 - {type: Pressure, name: D, P: 5}
 - {type: Junction, name: J}
 - {type: C, name: A, C: 2, Vinit: 100}
 - {type: RL, name: in, from: P, to: J, R: 2, L: 0.1}
 - {type: R, name: j, from: J, to: A, R: 1}
 - {type: R, name: out, from: A, to: D, R: 3}
)YAML");
    HybridResistanceBinding r{"r","A","out",55,.1,.01,.5,.03,.5,2};
    HybridFeedbackNetwork m(cfg,{r},c);
    m.advance(.125); // fixed, already accepted controller history
    const Vector p{80*pa,5*pa};const std::vector<std::string> ports{"P","D"};
    const double t=m.time_s(),h=.1;
    auto base=m.clone();const auto q=base->advance_ports(t,h,ports,p,&j);
    check(j.size()==2&&j[0].size()==2,"RL multiport tangent absent");
    double error=0;
    for(std::size_t k=0;k<p.size();++k){
        auto lo=m.clone(),hi=m.clone();auto a=p,b=p;a[k]-=1.;b[k]+=1.;
        const auto qa=lo->advance_ports(t,h,ports,a),qb=hi->advance_ports(t,h,ports,b);
        for(std::size_t i=0;i<p.size();++i){
            const double fd=(qb[i]-qa[i])/2.;
            error=std::max(error,std::abs(fd-j[i][k]));
            near(j[i][k],fd,1e-15,"Independent centered port derivative");
        }
    }
    check(j[0][0]>0&&j[1][1]>0,"Inward sign");
    // One complete control window is allowed: the endpoint remap does not
    // modify the transport accumulated before that endpoint.
    auto endpoint=m.clone();endpoint->advance_ports(t,.125,ports,p,&j);
    check(j.size()==2,"Endpoint-only control tangent");
    auto crossed=m.clone();crossed->advance_ports(t,.2,ports,p,&j);
    check(j.empty(),"Internal controller remap must fall back to FD");
    auto adaptive=c;adaptive.adaptive=true;adaptive.relative=1e-3;
    HybridFeedbackNetwork a(rc,{},adaptive);
    a.advance_ports(0,.02,{"S"},{10*pa},&j);check(j.empty(),"Adaptive tangent falsely certified");
    bool bad=false;
    try{n.advance_ports(0,.1,{"S"},{10*pa},&j);}catch(const std::invalid_argument&){bad=true;}
    check(bad&&j.empty(),"Failed trial left stale tangent");
    std::cout<<std::setprecision(17)<<"EON_HYBRID_TANGENT analytic_rc "<<exact<<" fd_max_abs_m3_per_pa "<<error
             <<" transport "<<q[0]<<'\n';
}
