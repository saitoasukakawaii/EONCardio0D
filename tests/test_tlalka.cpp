#include "integration.hpp"
#include "mechanics.hpp"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace {
using namespace eon::cardio::experimental::tlalka;

void check(bool ok,const char* what) {
    if(!ok) throw std::runtime_error(what);
}

void near(double v,double w,double tol,const char* what) {
    check(std::abs(v-w)<=tol,what);
}

template<class Exception,class F> void rejects(F f) {
    try { f(); } catch(const Exception&) { return; }
    throw std::runtime_error("expected exception");
}

void walls() {
    for(auto law:{Law::supplement,Law::eq10,Law::slope6,Law::eq6}) {
        for(double x:{-.81,-.5,0.,.13,.72,.98}) {
            const auto v=x*limit(law);
            const double h=.00002;
            const auto y=wall(law,v,61.11);
            const auto z=wall(law,-v,61.11);
            near(y.p,-z.p,1e-12,"odd pressure primitive");
            near(y.dp,z.dp,1e-12,"even pressure tangent");
            const auto d=(wall(law,v+h,61.11).p-wall(law,v-h,61.11).p)/(2*h);
            near(d,y.dp,1e-7*std::max(y.dp,1.),"wall tangent");
        }
        for(double sign:{-1.,1.}) {
            rejects<std::domain_error>([&]{ wall(law,sign*limit(law),50); });
            rejects<std::domain_error>([&]{ wall(law,sign*(limit(law)+1),50); });
        }
        const Model model(law,0);
        const auto state=model.observe(model.start,0,{});
        for(double p:state.pressure) near(p,7,1e-13,"initial pressure");
        for(double q:state.flow) near(q,0,1e-10,"initial flow");
        near(state.afferent,100,1e-13,"initial sensor");
        near(model.observe(model.start,295,{}).pressure[LowerV],-23,1e-12,"offset");
        near(model.observe(model.start,535,{}).pressure[LowerV],-23,1e-12,"release");
    }
    for(double t:{0.,280.,550.,700.}) near(bias(t),0,0,"rest");
    for(double t:{310.,400.,520.}) near(bias(t),-60,0,"plateau");
    for(double t:{281.,298.,309.,522.,541.,549.}) {
        const auto d=(bias(t+.0001)-bias(t-.0001))/.0002;
        const double exact=(t<310?-1.:1.)*pi*std::sin(pi*(t-(t<310?280.:520.))/30);
        near(d,exact,2e-9,"bias derivative");
    }
}

void mechanics(Law mode) {
    constexpr int hz=2000;
    const Model m(mode,0,false);
    const eon::cardio::Network net(mechanical_circuit(mode));
    auto s=net.initial();
    double last=0,dp=0,dv=0,dq=0;
    int beats=0,n=0;
    const auto b=run(m,hz,8.3,[&](const Snapshot& u){
        check(u.on_grid,"fixed-period event must align to grid");
        if(n) s=net.step(u.t,u.t-last,s);
        last=u.t;
        beats=u.beat.index;
        ++n;
        for(std::size_t k=0;k<11;++k) {
            dp=std::max(dp,std::abs(u.read.pressure[k]-s.p[k]));
            dv=std::max(dv,std::abs(u.x[k]-s.v[k]));
        }
        std::size_t back=12;
        for(std::size_t k=0;k<12;++k) {
            const double q=s.q[k]+(paths[k].valve?s.q[back++]:0);
            dq=std::max(dq,std::abs(q-u.read.flow[k]));
        }
        check(back==s.q.size(),"parallel branch order");
    });
    std::cout<<"law "<<static_cast<int>(mode)<<" Network 10 beats p="<<dp<<" v="<<dv
             <<" q="<<dq<<" drift="<<b.drift<<'\n';
    check(n==16601 && beats==10,"fixed beat count");
    check(dp<=1e-6 && dv<=1e-6 && dq<=1e-5,"mechanical trajectory");
    check(b.drift<=1e-7 && !b.splits,"mechanical conservation");
}

void delays() {
    const Model m(Law::supplement,0);
    History h(2000);
    near(h.read(-.1),100,0,"prehistory");
    rejects<std::domain_error>([&]{ h.read(0); });
    // Cubic data and a compatible sensor derivative. Force multiple wraps.
    for(int i=0;i<=23000;++i) {
        const double t=i/2000.;
        Reading p{};
        p.afferent=100+t*t*t;
        p.pressure[Ao]=p.afferent+m.pole*3*t*t;
        h.record(m,p);
        if(i>10000) {
            const auto s=h.past(t+.00025);
            near(s.cardiac,100+std::pow(t+.00025-2,3),2e-11,"2s delay");
            near(s.venous,100+std::pow(t+.00025-5,3),2e-11,"5s delay");
            near(s.vagal,100+std::pow(t+.00025-.2,3),2e-11,"0.2s delay");
        }
    }
    rejects<std::domain_error>([&]{ h.read(1.); });
    rejects<std::domain_error>([&]{ h.read(15.); });

    for(std::size_t setting=0;setting<sets.size();++setting) {
        const Model model(Law::supplement,setting);
        const auto input=model.derivative(model.start,model.observe(model.start,0,{}),{100,100,100});
        int events=0,grid=0;
        double last=0,lv=model.start[LV],period=.83;
        const auto stats=run(model,4000,10.,[&](const Snapshot& s){
            if(s.on_grid) ++grid;
            near(s.x[LV]-lv,s.moved.mv-s.moved.av,2e-11,"left ventricular balance");
            check(s.moved.mv_back>=0 && s.moved.av_back>=0 &&
                  s.moved.mv+s.moved.mv_back>=-1e-12 &&
                  s.moved.av+s.moved.av_back>=-1e-12,"flow signs");
            if(s.beat.index!=events) {
                ++events;
                near(s.t,last+period,1e-12,"event time");
                near(s.t,s.beat.start,1e-12,"phase reset");
                near(s.beat.period,.83+s.x[SymPeriod]+s.x[VagPeriod],1e-13,"new period");
                near(s.beat.left_peak,1.75+s.x[LeftPeak],1e-13,"left peak");
                near(s.beat.right_peak,.52+s.x[RightPeak],1e-13,"right peak");
                last=s.t; period=s.beat.period;
            }
            const auto delayed=[&](Space k,double delay,double tau) {
                if(s.t<=delay)
                    near(s.x[k],-tau*input[k]*std::expm1(-s.t/tau),1e-9,"delayed step response");
            };
            delayed(VagPeriod,.2,.75*model.gains.tau);
            delayed(SymPeriod,2,model.gains.tau);
            delayed(UpperR,2,6);
            delayed(UpperTone,5,20);
            delayed(LowerTone,5,20);
            lv=s.x[LV];
        });
        check(grid==40001 && events>5 && stats.drift<1e-7,"closed-loop integration");
    }
}

void split_and_guards() {
    const Model m(Law::eq10,0,false);
    const History h(2000);
    State x=m.start;
    x[LowerV]=499.98;
    const double start=inventory(x);
    Balance b;
    const auto moved=step(m,h,{},x,0,.0005,b,1.6);
    check(b.splits>0 && b.max_depth>0 && b.lower<500,"stiff step");
    near(x[LV]-m.start[LV],moved.mv-moved.av,1e-11,"discard rejected trial");
    near(inventory(x),start,1e-10,"stiff-step inventory");
    const Model source(Law::supplement,0);
    double origin=source.start[LV],q=0;
    const auto resolved=run(source,2000,6.485,[&](const Snapshot& e){
        near(e.x[LV]-origin,e.moved.mv-e.moved.av,1e-10,"substep transport");
        q=e.read.flow[0]; origin=e.x[LV];
    },1.6,true);
    check(resolved.splits==resolved.valve_splits && resolved.splits>0 &&
          resolved.drift<1e-7,"valve subdivision");
    near(q,12.82649,.2,"aortic opening pressure-reference flow");
    rejects<std::invalid_argument>([]{ History invalid(999); });
    rejects<std::invalid_argument>([]{ History invalid(16001); });
    rejects<std::out_of_range>([]{ Model invalid(Law::eq6,3); });
    rejects<std::invalid_argument>([]{ auto bad=sets[0]; bad.tau=0; Model invalid(Law::eq6,bad); });
    rejects<std::invalid_argument>([&]{ run(m,2000,.0021,[](Snapshot){}); });
    rejects<std::invalid_argument>([&]{ run(m,2000,0,[](Snapshot){}); });
    rejects<std::invalid_argument>([&]{ run(m,2000,1,[](Snapshot){},0); });
    rejects<std::domain_error>([&]{ auto bad=m.start; bad[LowerR]=-1.5; m.observe(bad,0,{}); });
    rejects<std::domain_error>([&]{ auto bad=m.start; bad[LeftPeak]=-2; m.next({},bad); });
}
}

int main() try {
    std::cout<<std::setprecision(12);
    walls();
    split_and_guards();
    for(auto mode:{Law::supplement,Law::eq10,Law::slope6,Law::eq6}) mechanics(mode);
    delays();
    std::cout<<"Tlalka 2026 mechanics, event schedule, history and conservation checked\n";
    return 0;
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
