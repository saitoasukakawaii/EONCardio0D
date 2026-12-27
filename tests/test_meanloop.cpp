#include "equilibrium.hpp"
#include <iostream>
#include <limits>

namespace {
using namespace eon::cardio::experimental::meanloop;

void close(double a,double b,double eps=1e-11) {
    if(!(std::abs(a-b)<=eps)) throw std::runtime_error("unexpected mean-loop response");
}

template<class F> void rejects(F operation) {
    try { operation(); }
    catch(const std::domain_error&) { return; }
    throw std::runtime_error("expected invalid input");
}

void sign_check(Parameters param) {
    Model model;
    model.parameters=param;
    model.feedback=false;
    const auto p=calibration(param);
    // ES=ED, so no pump output. The pressure difference must decay and
    // external fluid must enter the venous compartment only.
    const State x{p.v0,p.v0,980,2900,.5,0,0};
    const auto o=model.observe(x);
    close(o.pa,70); close(o.pv,0); close(o.co,0); close(60*o.hz,110);
    const auto d=model.rhs(x,3.);
    close(d[0],0); close(d[1],0); close(d[4],0);
    close(d[2],-70/o.resistance);
    close(d[3],70/o.resistance+3);
    close(d[2]+d[3],d[5]);
    auto below=x;
    below[3]-=10*p.cv;
    close(model.rhs(below,0)[1],0); // even when Pv < -P0
    // In the unforced zero-gradient state the closed diodes remain closed.
    auto stationary=x;
    stationary[2]=700;
    const auto y=rk4(model,stationary,.025,0);
    for(std::size_t i=0;i<x.size();++i) close(y[i],stationary[i]);
    model.feedback=true;
    close(model.rhs(x,0)[4],0);
    if (!(model.rhs(stationary,0)[4]>0)) throw std::runtime_error("feedback direction");
    auto high=x;
    high[2]+=100;
    if (!(model.rhs(high,0)[4]<0)) throw std::runtime_error("feedback direction");
    for (const double v: {-1.,1.01,std::numeric_limits<double>::infinity()}) {
        auto bad=x; bad[4]=v;
        rejects([&]{ (void)model.rhs(bad,0); });
    }
    auto invalid=x; invalid[1]=1e5;
    rejects([&]{ (void)model.rhs(invalid,0); });
    invalid=x; invalid[0]=p.v0-.001;
    rejects([&]{ (void)model.rhs(invalid,0); });
    rejects([&]{ (void)rk4(model,x,0,0); });
    rejects([&]{ (void)model.rhs(x,std::numeric_limits<double>::quiet_NaN()); });
    model.contractility_scale=0;
    rejects([&]{ (void)model.observe(x); });
}

void steady(Parameters param) {
    Model m;
    m.parameters=param;
    m.feedback=false;
    const auto p=calibration(param);
    for(double s:{0.,.25,.5,.75,1.}) {
        const double threshold=3800-400*s;
        for(double factor:{.01,1.,4.}) {
            m.contractility_scale=factor;
            for(double excess:{-600.,0.,.00001,10.,1000.,5000.}) {
                const double total=threshold+excess;
                const auto x=equilibrium(m,total,s);
                const auto o=m.observe(x);
                close(x[4],s);
                close(x[2]+x[3],total);
                close(o.co,o.cap,1e-9);
                if(excess<=0) {
                    close(o.co,0);
                    close(o.pa,excess/(4+p.cv));
                    close(x[0],p.v0);
                } else if(!(o.co>0 && o.pv>0)) throw std::runtime_error("nonpositive output");
                const auto y=rk4(m,x,.025,0);
                for(std::size_t i=0;i<x.size();++i) close(y[i],x[i],1e-10);
            }
        }
    }
    m.contractility_scale=.1;
    const auto weak=equilibrium(m,4800);
    if(!(weak[0]>p.v0 && weak[1]>weak[0])) throw std::runtime_error("work-limited stroke");
    m.contractility_scale=4.;
    close(equilibrium(m,4800)[0],p.v0); // complete emptying
    m.contractility_scale=1.;
    m.feedback=true;
    for(double v:{3000.,3400.,3500.,3825.,4825.,8000.}) {
        const auto x=equilibrium(m,v);
        const auto o=m.observe(x);
        close(x[4],1/(1+std::exp(p.gain*(o.pa-70))));
        close(o.co,o.cap,1e-10);
        if(param==Parameters::text_s1 && v==4825.)
            close(o.pa,69.97723808,1e-7);
    }
    rejects([&]{ (void)equilibrium(m,0); });
    rejects([&]{ (void)equilibrium(m,1); }); // would require negative Vv
    rejects([&]{ (void)equilibrium(m,std::numeric_limits<double>::infinity()); });
    rejects([&]{ (void)equilibrium(m,4800,-.1); });
    m.refill_gain=.01;
    rejects([&]{ (void)equilibrium(m,4800); });
}

void ejection_transition() {
    Model m;
    m.parameters=Parameters::text_s1;
    m.contractility_scale=.41208333333333336;
    // State at t=362.15 s of the two-observation experiment (T=2233 1/3).
    const State x{7.1441389644626403,15.195465716197699,876.41445234677815,
                  2856.9188809865559,.99866838998311291,1500,0};
    const double h=.05;
    const auto a=m.rhs(x,0);
    const auto b=m.rhs(add(x,a,h/2),0);
    const auto c=m.rhs(add(x,b,h/2),0);
    const auto invalid=add(x,c,h);
    rejects([&]{ (void)m.observe(invalid); });
    rejects([&]{ (void)rk4(m,invalid,h,0); });
    StepStats stats;
    const auto y=rk4(m,x,h,0,&stats);
    if(stats.splits!=1 || stats.max_depth!=1)
        throw std::runtime_error("missed ejection crossing");
    const auto z=rk4(m,rk4(m,x,h/2,0),h/2,0);
    for(std::size_t i=0;i<z.size();++i) close(y[i],z[i]);
    close(y[2]+y[3],x[2]+x[3]);
    close(y[5],x[5]);
}

void resistance_check(Parameters param) {
    Model m;
    m.parameters=param;
    m.feedback=false;
    const auto p=calibration(param);
    const State x{p.v0,p.v0,980,2900-5*p.cv,.5,0,0};
    const auto base=m.observe(x);
    m.resistance_scale=.001;
    const auto o=m.observe(x);
    close(o.resistance,.001*base.resistance);
    close(o.cap*.001,base.cap);
    close(o.work,base.work);
    StepStats stats;
    const double h=.1;
    // Both pressures equilibrate below zero. Pump and inflow stay off.
    const double gap=(o.pa-o.pv)*std::exp(-h*(.25+1/p.cv)/o.resistance);
    const auto y=rk4(m,x,h,0,&stats);
    const auto end=m.observe(y);
    close(end.pa-end.pv,gap,1e-7);
    close(end.co,0);
    close(y[2]+y[3],x[2]+x[3]);
    if(stats.splits!=31 || stats.max_depth!=5 || stats.vascular_splits!=stats.splits)
        throw std::runtime_error("unexpected relaxation step count");
    if(!(stats.max_pair_defect<=1e-11)) throw std::runtime_error("inexact pair balance");
    const auto infused=rk4(m,x,h,12.5);
    close(infused[2]+infused[3],x[2]+x[3]+1.25);
    close(infused[5],1.25);
    // The analytic constant-flow constraint does not apply to CVP refill.
    m.refill_gain=.5;
    const auto refill=rk4(m,x,h,12.5);
    if(!(refill[6]>0)) throw std::runtime_error("missing refill");
    close(refill[2]+refill[3],x[2]+x[3]+refill[5],1e-9);
    close(refill[5]-refill[6],1.25);
    m.refill_gain=0;
    for(double r:{.001,.2,1.,2.5}) {
        m.resistance_scale=r;
        m.feedback=true;
        const auto obs=m.observe(equilibrium(m,4825));
        close(obs.co,obs.cap,1e-8);
    }
    for(double r:{0.,-.1,std::numeric_limits<double>::quiet_NaN(),
                  std::numeric_limits<double>::infinity(),std::numeric_limits<double>::max()}) {
        m.resistance_scale=r;
        rejects([&]{ (void)m.observe(x); });
    }
    m.resistance_scale=1e-12;
    rejects([&]{ (void)rk4(m,x,h,0); });
}

void transient() {
    Model m;
    m.parameters=Parameters::text_s1;
    const auto p=calibration(m.parameters);
    State x{2*p.v0,3*p.v0,4825.*7/36,4825.*29/36,.5,0,0};
    for(int i=0;i<3600*20;++i) {
        const double q=i>=12000 && i<32000 ? -1. : i>=40000 && i<60000 ? 1. : 0.;
        x=rk4(m,x,.05,q);
        close(x[2]+x[3],4825+x[5],1e-7);
        if(i+1==32000) {
            close(x[5],-1000,1e-7);
            // Independent reduced-coordinate DOP853 at t=1600 s.
            close(m.observe(x).pa,54.26720074,.0002);
            close(m.observe(x).pv,1.63884674,.0002);
        }
    }
    close(x[5],0,1e-7);
    close(m.observe(x).pa,69.97723808,.0002);
    close(m.observe(x).co,46.02850273,.003);
}
}

int main() try {
    sign_check(Parameters::table);
    sign_check(Parameters::text_s1);
    steady(Parameters::table);
    steady(Parameters::text_s1);
    resistance_check(Parameters::table);
    resistance_check(Parameters::text_s1);
    ejection_transition();
    transient();
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
