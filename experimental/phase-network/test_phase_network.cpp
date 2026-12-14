#include <eoncardio0d/phase_network.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio::phase;
void check(bool b,const char* m){if(!b)throw std::runtime_error(m);}
void near(double a,double b,double tol,const char* m){check(std::isfinite(a)&&std::abs(a-b)<=tol,m);}
template<class F> void reject(F&& f){bool caught=false;try{f();}catch(const std::exception&){caught=true;}check(caught,"Expected rejection");}
int main(){
    Config c{{"a","b"},{{"ab",0,1,2.,false}},{{"only",1.,{{2.,0.},{3.,0.}},{true}}}};
    Network n(c);const Vector v{8.,3.};
    const auto u=n.cycle(v,{{10},Scheme::backward_euler});
    const double d0=8./2.-3./3.,rate=(1./2.+1./3.)/2.;
    const double expected=d0*std::pow(1.+rate/10.,-10.);
    near(u.end.p[0]-u.end.p[1],expected,2e-12,"BE scalar mode");
    near(u.net_ml[0],v[0]-u.end.v[0],2e-12,"BE signed transport");
    const auto p=n.periodic(10.,{{10},Scheme::backward_euler});
    near(p.initial.v[0],4.,2e-12,"constant periodic equilibrium");
    near(p.reduced_monodromy[0][0],std::pow(1.+rate/10.,-10.),2e-12,"BE reduced multiplier");
    Config sw{{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
      {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
       {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
    Network hybrid(sw);const Grid g{{400,400},Scheme::trapezoidal};
    State left,right;double tl=-1.,tr=-2.;
    const auto orbit=hybrid.periodic(20.,g,[&](std::size_t k,double t,const State& y){
        if(k==0&&std::abs(t-.7)<1e-14){left=y;tl=t;}
        if(k==1&&std::abs(t-.7)<1e-14){right=y;tr=t;}
    });
    check(left.v.size()==3&&right.v.size()==3&&tl==tr&&left.v==right.v,"fixed switch resets volume/time");
    check(left.q[0]==0.&&right.q[2]==0.,"scheduled valve gating");
    near(right.p[0],left.v[0]+1.,1e-13,"one-sided pressure jump");
    check(orbit.closure_ml<1e-9&&orbit.cycle.max_inventory_error_ml<1e-9&&orbit.cycle.max_step_balance_ml<1e-9,"periodic conservation");
    const auto check_tangent=[&](Parameter p0){
        const auto tangent=hybrid.periodic_tangent(20.,g,p0);
        auto plus=sw,minus=sw;constexpr double eps=1e-5;
        if(p0.kind==ParameterKind::relative_resistance){
            plus.branches[p0.index].resistance*=1.+eps;minus.branches[p0.index].resistance*=1.-eps;
        }else{
            for(std::size_t k=0;k<sw.phases.size();++k){
                if(p0.phase_index!=all_phases&&p0.phase_index!=k)continue;
                auto& a=plus.phases[k].storage[p0.index];auto& b=minus.phases[k].storage[p0.index];
                if(p0.kind==ParameterKind::relative_compliance){a.compliance*=1.+eps;b.compliance*=1.-eps;}
                else {a.reference_volume+=eps;b.reference_volume-=eps;}
            }
        }
        const auto a=Network(plus).periodic(20.,g).initial.v,b=Network(minus).periodic(20.,g).initial.v;
        for(std::size_t i=0;i<a.size();++i)near(tangent.initial_volume[i],(a[i]-b[i])/(2.*eps),2e-6,"fixed point derivative");
        check(tangent.max_residual_ml<1e-9,"tangent closure and inventory");
    };
    check_tangent({ParameterKind::relative_resistance,0,all_phases});
    check_tangent({ParameterKind::relative_compliance,0,1});
    check_tangent({ParameterKind::relative_compliance,1,all_phases});
    check_tangent({ParameterKind::reference_volume_ml,0,1});
    reject([&]{hybrid.cycle({2.,3.,4.},{{1},Scheme::trapezoidal});});
    reject([&]{hybrid.observe(0,{-1.,2.,3.});});
    auto bad=sw;bad.phases[0].storage[0].compliance=0.;reject([&]{Network q(bad);});
    bad=sw;for(auto& s:bad.phases)s.open={true,false,false};
    reject([&]{Network(bad).periodic(20.,g);});
    bad=c;bad.branches[0].forward_only=true;reject([&]{Network(bad).observe(0,{1.,9.});});
    reject([&]{hybrid.periodic_tangent(20.,g,{ParameterKind::relative_resistance,0,1});});
    std::cout<<"Phase network: analytic BE, resets, balance, four tangents and rejection tests passed\n";
}
