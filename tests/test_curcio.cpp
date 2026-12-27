#include "profiles.hpp"
#include "equilibrium.hpp"
#include "step_control.hpp"

namespace {
using namespace study;
void near(double a,double b,double tol=1e-10) {
    if(!(std::abs(a-b)<=tol)) throw std::runtime_error("Curcio mismatch");
}
template<class Op> void rejects(Op op) {
    try { op(); } catch(const std::domain_error&) { return; }
    throw std::runtime_error("inadmissible parameter accepted");
}

void check_case(const Case& spec) {
    const auto& p=spec.inputs;
    auto [model,x]=curcio::prepare(p);
    const auto o=model.observe(x);
    near(o.pa,p.pa_set);
    near(o.pv,spec.pv,.00005);
    near(o.hz*60,(p.hr_min+p.hr_max)/2);
    near(o.resistance/.06,(p.r_min+p.r_max)/2);
    near(o.work,(p.work_min+p.work_max)/2);
    near(o.co,o.cap);
    near(x[0],p.v0*1000);
    near(x[2]+x[3],p.total*1000);
    near(o.refill,0);
    const auto rate=model.rhs(x,0);
    for(std::size_t i:{2u,3u,4u,5u,6u}) near(rate[i],0);
    if(!(rate[1]>0)) throw std::runtime_error("starred ED is not the filling map");

    // Both signs in Eq. 49 and the pressure balance with zero pump stroke.
    model.feedback=false;
    for(double q:{-1.,1.}) {
        auto a=x;
        a[3]+=q*1000*p.cv;
        near(model.observe(a).refill*.06,-q*p.refill);
        const auto d=model.rhs(a,-1.2);
        near(d[2]+d[3],d[5]);
        near(d[5],-1.2+d[6]);
    }
    model.refill_gain=0;
    x[1]=x[0];
    const auto d=model.rhs(x,0);
    near(d[2],-o.cap);
    near(d[3],o.cap);
    const double gap=o.pa-o.pv;
    near((d[2]/p.ca-d[3]/p.cv)/1000,-gap*(1/p.ca+1/p.cv)/(1000*o.resistance));
    if(!(d[2]<0)) throw std::runtime_error("arterial sign");

    if(p.hr_min==0) {
        x[4]=0;
        const auto z=model.rhs(x,0);
        near(z[0],0);
        near(z[1],0);
        const auto rest=equilibrium(model,p.total*1000,0);
        const auto a=model.observe(rest);
        near(a.co,0);
        near(a.pv,a.pa);
    }
    model.feedback=true;
    const auto rest=equilibrium(model,p.total*1000);
    for(double r:model.rhs(rest,0)) near(r,0,1e-8);
    const auto y=rk4(model,rest,.6,0);
    for(std::size_t j=0;j<rest.size();++j) near(y[j],rest[j],1e-8);
}

void accuracy() {
    const auto system=curcio::prepare(cases.back().inputs);
    const auto& m=system.model;
    const auto& x=system.initial;
    AccuracyStats stats;
    const auto y=controlled_rk4(m,x,.6,0,stats);
    // DOP853 in pressure coordinates at t=0.01 min. This start-up
    // discrepancy is invisible on a grid of whole-minute samples.
    const double ref=72.67619569380979;
    if(!(std::abs(m.observe(rk4(m,x,.6,0)).pa-ref)>.02 && stats.rejected>0 &&
         stats.accepted_ratio<=1 && stats.checks==1+2*stats.rejected))
        throw std::runtime_error("missing local error control");
    near(m.observe(y).pa,ref,1e-5);
    near(.06*m.observe(y).co,2.825226251122514,1e-6);
    near(y[0],9.355206216953238,1e-5);
    near(y[1],43.35310815486679,1e-5);
    const auto z=controlled_rk4(m,y,.6,-2.,stats);
    near(z[2]+z[3]-x[2]-x[3],z[5]);
    near(z[5]-z[6],-1.2);
    near(stats.max_ledger_error_ml,0);
    ErrorLimits lim;
    lim.max_depth=0;
    rejects([&]{ (void)controlled_rk4(m,x,.6,0,stats,lim); });
    lim.max_depth=20;
    rejects([&]{ (void)controlled_rk4(m,x,.6,0,stats,lim); });
    lim.max_depth=12;
    for(double v:{-1.,0.,std::numeric_limits<double>::infinity(),
                  std::numeric_limits<double>::quiet_NaN()}) {
        lim.volume_ml=v;
        rejects([&]{ (void)controlled_rk4(m,x,.6,0,stats,lim); });
    }
    Model original;
    AccuracyStats fixed;
    State base{20,40,980,4020,.5,0,0};
    const auto a=controlled_rk4(original,base,.05,0,fixed);
    near(a[2]+a[3],5000);
}

void invalid() {
    for(auto member:{&Inputs::v0,&Inputs::p0,&Inputs::k,&Inputs::rv,&Inputs::ca,
                     &Inputs::cv,&Inputs::va_zero,&Inputs::cut,&Inputs::sat,&Inputs::pa_set,
                     &Inputs::total,&Inputs::hr_min,&Inputs::hr_max,&Inputs::work_min,
                     &Inputs::work_max,&Inputs::r_min,&Inputs::r_max,&Inputs::vv_min,
                     &Inputs::vv_max,&Inputs::refill}) {
        for(double v:{-1.,std::numeric_limits<double>::quiet_NaN(),
                      std::numeric_limits<double>::infinity()}) {
            auto p=cases[0].inputs;
            p.*member=v;
            rejects([&]{(void)curcio::prepare(p);});
        }
    }
    auto p=cases[1].inputs;
    p.hr_min=p.hr_max+1;
    rejects([&]{(void)curcio::prepare(p);});
    p=cases[1].inputs;
    p.r_min=p.r_max+1;
    rejects([&]{(void)curcio::prepare(p);});
    p=cases[1].inputs;
    p.vv_min*=1.1;
    auto c=curcio::coefficients(p).get(); // literal perturbation reverses these endpoints
    near(c.unstressed(1),2090);
    near(c.unstressed(0),2000);
    c.systole=1/c.hz_max;
    rejects([&]{(void)Coefficients{c};});
}
}

int main() {
    for(const auto& s:cases) check_case(s);
    const auto [m,x]=curcio::prepare(cases.back().inputs);
    near(m.rhs(x,0)[0]*60,383.120879776,1e-7);
    near(m.rhs(x,0)[1]*60,212.521140754,1e-7);
    accuracy();
    invalid();
}
