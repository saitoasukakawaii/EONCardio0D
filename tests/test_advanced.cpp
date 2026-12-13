#include <eoncardio0d/experimental/implicit.hpp>
#include <eoncardio0d/experimental/feedback.hpp>
#include <cmath>
#include <iostream>
#include <iomanip>
#include <stdexcept>

using namespace eon::cardio::experimental;
void check(bool v) {if(!v) throw std::runtime_error("advanced test failed");}
void near(double v,double ref,double tol) {
    if(!std::isfinite(v)||std::abs(v-ref)>tol) {
        std::cerr<<std::setprecision(17)<<"value="<<v<<" reference="<<ref<<" tolerance="<<tol<<'\n';
        throw std::runtime_error("analytic comparison failed");
    }
}
void rc() {
    // Vdot=Q; Q=(10-V/C)/R. Algebraic Q is not a derivative state.
    ResidualSystem model{{true,false},{1.,1.},
        [](double,const Vector& x,const Vector& d){return Vector{d[0]-x[1],2*x[1]+x[0]/2-10};},
        [](double,const Vector&,const Vector&,double a){return Matrix{{a,-1},{.5,2}};}};
    auto init=consistent_initial(model,0,{0,0},{0,0});
    near(init.x[1],5,1e-10); near(init.xdot[0],5,1e-10);
    auto old=init, prev=init;
    for(int k=1;k<=200;++k) {
        auto next=implicit_step(model,.005*k,prev,k==1?nullptr:&old);
        check(next.order==(k==1?1u:2u));
        old=prev; prev=std::move(next);
        near(prev.xdot[0],prev.x[1],1e-9);
    }
    near(prev.x[0],20*(1-std::exp(-.25)),2e-5);
    // Excessive step ratio deliberately restarts at order one.
    check(implicit_step(model,1.02,prev,&old).order==1);
    // Finite-difference and analytic combined Jacobians agree.
    NewtonOptions comparison;
    comparison.scaled_residual_tolerance=1e-13;
    auto exact=implicit_step(model,.01,init,nullptr,comparison);
    model.jacobian={};
    auto fd=implicit_step(model,.01,init,nullptr,comparison);
    near(fd.x[0],exact.x[0],1e-11);
    near(fd.x[1],exact.x[1],1e-11);
}
void rcr() {
    // Pin=12, Rp=2, Rd=4, C=3; exact storage V_eq=24, tau=4.
    ResidualSystem model{{true,false,false},{1,1,1},
        [](double,const Vector& x,const Vector& d){
            return Vector{d[0]-x[1]+x[2],2*x[1]+x[0]/3-12,4*x[2]-x[0]/3};},{}};
    auto prev=consistent_initial(model,0,{0,0,0},{0,0,0}),old=prev;
    near(prev.x[1],6,1e-9); near(prev.x[2],0,1e-9);
    for(int k=1;k<=400;++k) {
        auto next=implicit_step(model,.005*k,prev,k==1?nullptr:&old);
        old=prev;prev=std::move(next);
    }
    near(prev.x[0],24*(1-std::exp(-.5)),4e-5);
}
void manufactured() {
    // Time-varying elastance, inertial flow, signed quadratic loss and a
    // zero-storage junction. A separate exact trajectory defines forcing.
    auto forcing=[](double t) {
        const double v=2+std::sin(t),q=std::cos(t),p=(2+.25*std::sin(t))*v;
        return p+2*q+.7*q*std::abs(q)-.3*std::sin(t);
    };
    ResidualSystem model{{true,true,false},{1,1,1},
        [forcing](double t,const Vector& x,const Vector& d){
            return Vector{d[0]-x[1],
                .3*d[1]+2*x[1]+.7*x[1]*std::abs(x[1])+x[2]-forcing(t),
                x[2]-(2+.25*std::sin(t))*x[0]};},{}};
    auto prev=consistent_initial(model,0,{2,1,0},{0,0,0}),old=prev;
    near(prev.x[2],4,1e-9); near(prev.xdot[0],1,1e-9);
    for(int k=1;k<=800;++k) {
        auto next=implicit_step(model,.005*k,prev,k==1?nullptr:&old);
        old=prev;prev=std::move(next);
    }
    near(prev.x[0],2+std::sin(4.),6e-5);
    near(prev.x[1],std::cos(4.),6e-5);
    check(prev.x[1]<0);
}
void retry() {
    ResidualSystem model{{true},{1},
        [](double,const Vector& x,const Vector& d){return Vector{d[0]-1-x[0]*x[0]};},{}};
    const auto initial=consistent_initial(model,0,{0},{0});
    bool failed=false;
    try {(void)implicit_step(model,.6,initial);} catch(const SolveFailure&) {failed=true;}
    check(failed);
    const auto recovered=advance_with_retry(model,.6,initial);
    check(recovered.size()>1); near(recovered.back().time_s,.6,1e-14);
    near(initial.x[0],0,0);
    for(const auto& v:recovered) check(v.order==1 && v.scaled_residual<=1e-10);
    ResidualSystem singular{{false},{1},
        [](double,const Vector&,const Vector&){return Vector{1};},{}};
    failed=false;
    try {(void)consistent_initial(singular,0,{0},{0});} catch(const SolveFailure&) {failed=true;}
    check(failed);
}
void feedback() {
    // Unit target observed at 1 s, arrives at 1.5 s. Nonuniform sampling
    // must integrate exactly across the delayed change, never anticipate.
    DelayedFirstOrder d(0,0,0,2,.5,0,1);
    near(d.advance(1,1),0,0);
    near(d.advance(1.25,1),0,0);
    near(d.advance(2,1),1-std::exp(-.25),1e-14);
    near(d.advance(3,5),1-std::exp(-.75),1e-14);
    near(d.advance(4,0),1-std::exp(-1.25),1e-14);
    near(d.advance(5,0),(1-std::exp(-1.5))*std::exp(-.25),1e-14);
    DelayedFirstOrder zero(0,0,0,1,0,-1,1);
    near(zero.advance(1,-5),0,0); near(zero.advance(2,-1),std::exp(-1.)-1,1e-14);
    PhaseClock clock(0,60);
    check(clock.advance(.75,120)==0); near(clock.phase(),.75,1e-14);
    check(clock.advance(1.,30)==1); near(clock.phase(),.25,1e-14);
    check(clock.advance(5.,60)==2); near(clock.phase(),.25,1e-14);
    check(clock.cycles()==3);
}
int main() {
    rc(); rcr(); manufactured(); retry(); feedback();
    std::cout<<"RC, RCR, nonlinear inertial DAE, rollback, delayed response and phase clock passed\n";
}
