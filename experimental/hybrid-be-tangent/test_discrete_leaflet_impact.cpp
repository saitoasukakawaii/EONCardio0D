#include <eoncardio0d/experimental/discrete_leaflet_impact.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace {
void near(double a,double b,double tol,const char* msg){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<msg<<": "<<a<<" vs "<<b<<'\n';
        throw std::runtime_error(msg);
    }
}
void require(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
}
int main(){
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 2}
 - {type: Pressure, name: B, P: 0}
 - {type: Leaflet, name: AV, from: A, to: B, CQ: 10, Kp: 100, Kf: 0, Kb: 0, Kv: 0, max_deg: 60, ref_deg: 75}
)YAML");
    HybridNetwork net(cfg);auto s=net.initial();
    for(unsigned i=1;i<=25;++i)s=net.advance(s,.001*static_cast<double>(i)).state;
    constexpr double end=.2;
    const auto z=discrete_upper_impact(cfg,s,end);
    const auto T=net.dof("Theta_rad_AV"),W=net.dof("Omega_rad_s_AV"),Q=net.dof("Q_AV");
    const Vector p{s.value.x[T],s.value.x[W],100.,2.,cfg.branches[0].stop};
    const auto exact=[&](const Vector& v){
        // Independent bisection of the scalar discrete guard, rather
        // than production quadratic formula or native event locator.
        double l=0.,r=end-s.value.time_s;
        for(unsigned i=0;i<100;++i){
            const double h=(l+r)/2;
            if(v[0]+h*v[1]+h*h*v[2]*v[3]*std::cos(v[4])<v[4])l=h;else r=h;
        }
        const double h=(l+r)/2;
        const double a=(1-std::cos(v[4]))/(1-std::cos(cfg.branches[0].reference));
        const double q=10*a*a*std::sqrt(v[3]);
        return Vector{s.value.time_s+h,v[1]+h*v[2]*v[3]*std::cos(v[4]),v[4],0.,q,(end-s.value.time_s)*q};
    };
    const auto native=[&](const Vector& v){
        auto c=cfg;c.branches[0].kp=v[2];c.nodes[0].pext=v[3];c.branches[0].stop=v[4];
        HybridNetwork n(c);auto x=s;x.value.x[T]=v[0];x.value.x[W]=v[1];
        const auto initial=HybridBETangent::consistent(n,x).accepted;
        const auto a=n.advance(initial,end,1e-12,0);
        require(a.events.size()==1&&a.events[0].kind=="upper_impact"&&a.substeps==2,"Changed native event sequence");
        return Vector{a.events[0].t,a.events[0].before,a.state.value.x[T],
            a.state.value.x[W],a.state.value.x[Q],a.net_ml[0]};
    };
    const std::vector<Vector> derivatives{z.event_time,z.preimpact_velocity,z.post_angle,
        z.post_velocity,z.post_flow,z.net};
    const Vector increments{.0001,.001,.05,.0002,.0001};
    double max_native=0.,max_reference=0.;
    for(std::size_t k=0;k<p.size();++k)for(double scale:{1.,.5}){
        const double eps=increments[k]*scale;
        auto lo=p,hi=p;lo[k]-=eps;hi[k]+=eps;
        const auto a=exact(lo),b=exact(hi),c=native(lo),d=native(hi);
        for(std::size_t i=0;i<derivatives.size();++i){
            const double x=derivatives[i][k],fd=(b[i]-a[i])/(2*eps),fn=(d[i]-c[i])/(2*eps);
            const double norm=1+std::abs(x);
            max_reference=std::max(max_reference,std::abs(x-fd)/norm);
            max_native=std::max(max_native,std::abs(x-fn)/norm);
            near(x,fd,2e-6*norm,"Independent discrete guard derivative");
            near(x,fn,3e-5*norm,"Native event, reset or transport derivative");
        }
    }
    near(z.root_defect,0.,1e-12,"Discrete guard closure");
    require(std::abs(z.event_time[2])>1e-6&&std::abs(z.event_time[4])>1e-3,"Nontrivial impact derivatives");
    bool rejected=false;
    try{(void)discrete_upper_impact(cfg,s,.026);}catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted horizon before event");
    auto bad=cfg;bad.branches[0].kf=1.;
    rejected=false;
    try{(void)discrete_upper_impact(bad,s,end);}catch(const std::invalid_argument&){rejected=true;}
    require(rejected,"Accepted unsupported damping");
    std::cout<<std::setprecision(17)<<"EON_DISCRETE_IMPACT tau "<<z.root_duration
        <<" guard_rate "<<z.guard_rate<<" max_reference "<<max_reference<<" max_native "<<max_native<<'\n';
}
