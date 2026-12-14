#include <eoncardio0d/experimental/phase_tangent.hpp>
#include <iostream>
using namespace eon::cardio::phase;
void check(bool condition,const char* message){if(!condition)throw std::runtime_error(message);}
void near(double a,double b,double tol,const char* message){
    check(std::isfinite(a)&&std::isfinite(b)&&std::abs(a-b)<=tol,message);
}
struct Sample {std::size_t phase;double t;State x;};
struct SampleTangent {std::size_t phase;double t;State x;ObservableTangent d;};
Config perturb(Config c,Parameter p,double e){
    if(p.kind==ParameterKind::relative_resistance)c.branches[p.index].resistance*=1.+e;
    else for(std::size_t k=0;k<c.phases.size();++k){
        if(p.phase_index!=all_phases&&p.phase_index!=k)continue;
        auto& s=c.phases[k].storage[p.index];
        if(p.kind==ParameterKind::relative_compliance)s.compliance*=1.+e;
        else s.reference_volume+=e;
    }
    return c;
}
int main(){
    Config c{{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
      {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
       {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
    const std::vector<Parameter> params={
        {ParameterKind::relative_resistance,0,all_phases},
        {ParameterKind::relative_resistance,1,all_phases},
        {ParameterKind::relative_compliance,0,1},
        {ParameterKind::relative_compliance,1,all_phases},
        {ParameterKind::reference_volume_ml,0,1},
        {ParameterKind::reference_volume_ml,2,all_phases}};
    constexpr double eps=1e-5;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid g{{40,30},scheme};
        const double theta=scheme==Scheme::backward_euler?1.:.5;
        for(const auto& p:params){
            std::vector<SampleTangent> actual;
            const auto out=periodic_observable_tangent(Network(c),20.,g,p,
                [&](std::size_t k,double t,const State& x,const ObservableTangent& d){actual.push_back({k,t,x,d});});
            std::vector<Sample> plus,minus;
            const auto a=Network(perturb(c,p,eps)).periodic(20.,g,[&](std::size_t k,double t,const State& x){plus.push_back({k,t,x});});
            const auto b=Network(perturb(c,p,-eps)).periodic(20.,g,[&](std::size_t k,double t,const State& x){minus.push_back({k,t,x});});
            check(actual.size()==plus.size()&&actual.size()==minus.size()&&actual.size()==72,"sample count");
            Vector integral(3);
            for(std::size_t i=0;i<actual.size();++i){
                const auto& s=actual[i];const auto& u=plus[i];const auto& v=minus[i];
                check(s.phase==u.phase&&s.phase==v.phase&&s.t==u.t&&s.t==v.t,"phase/time");
                for(std::size_t j=0;j<3;++j){
                    near(s.d.v[j],(u.x.v[j]-v.x.v[j])/(2*eps),3e-7,"volume derivative");
                    near(s.d.p[j],(u.x.p[j]-v.x.p[j])/(2*eps),3e-7,"pressure derivative");
                    near(s.d.q[j],(u.x.q[j]-v.x.q[j])/(2*eps),3e-7,"flow derivative");
                    if(!c.phases[s.phase].open[j])check(s.d.q[j]==0.,"closed derivative");
                    if(i&&s.phase==actual[i-1].phase){
                        const auto& pu=plus[i-1];const auto& pv=minus[i-1];
                        integral[j]+=(s.t-actual[i-1].t)*((1.-theta)*(pu.x.q[j]-pv.x.q[j])+theta*(u.x.q[j]-v.x.q[j]))/(2*eps);
                    }
                    near(s.d.net_ml[j],integral[j],3e-7,"running transport derivative");
                }
                if(i&&s.phase!=actual[i-1].phase)
                    check(s.d.v==actual[i-1].d.v&&s.d.net_ml==actual[i-1].d.net_ml&&s.t==actual[i-1].t,"identity tangent reset");
            }
            for(std::size_t j=0;j<3;++j)near(out.end.net_ml[j],(a.cycle.net_ml[j]-b.cycle.net_ml[j])/(2*eps),3e-7,"net transport derivative");
            check(out.max_inventory_tangent_ml<1e-9&&out.max_step_tangent_balance_ml<1e-9&&
                  out.max_cycle_tangent_balance_ml<1e-9&&out.closure_tangent_ml<1e-9,"tangent conservation");
        }
    }
    std::cout<<"12 synthetic discrete derivative protocols passed (V,P,Q, cumulative transport and event reset)\n";
}
