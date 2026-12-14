#pragma once
#include <eoncardio0d/phase_network.hpp>

namespace eon::cardio::phase {

// Fixed-grid derivative of all physical storage and branch observables.
// Parameter scale is identical to Network::periodic_tangent(). No timing
// derivative or clipping at a forward-only valve's admissibility boundary.
struct ObservableTangent {
    Vector v,p,q,net_ml;
};
using TangentObserver=std::function<void(std::size_t,double,const State&,const ObservableTangent&)>;
struct PeriodicObservableTangent {
    Periodic base;
    ObservableTangent initial,end;
    double max_inventory_tangent_ml=0.;
    double max_step_tangent_balance_ml=0.;
    double max_cycle_tangent_balance_ml=0.;
    double closure_tangent_ml=0.;
};
namespace tangent_detail {
inline bool storage_parameter(const Parameter& p,std::size_t node,std::size_t phase){
    return p.kind!=ParameterKind::relative_resistance&&p.index==node&&
           (p.phase_index==all_phases||p.phase_index==phase);
}
inline ObservableTangent observe(const Config& cfg,std::size_t k,const State& x,
                                  const Vector& dv,const Vector& net,const Parameter& p){
    ObservableTangent out{dv,Vector(dv.size()),Vector(cfg.branches.size()),net};
    const auto& s=cfg.phases[k];
    for(std::size_t i=0;i<dv.size();++i){
        const auto& c=s.storage[i];
        out.p[i]=dv[i]/c.compliance;
        if(storage_parameter(p,i,k)){
            if(p.kind==ParameterKind::relative_compliance)out.p[i]-=x.p[i];
            if(p.kind==ParameterKind::reference_volume_ml)out.p[i]-=1./c.compliance;
        }
    }
    for(std::size_t j=0;j<out.q.size();++j){
        if(!s.open[j])continue;
        const auto& b=cfg.branches[j];
        out.q[j]=(out.p[b.from]-out.p[b.to])/b.resistance;
        if(p.kind==ParameterKind::relative_resistance&&p.index==j)out.q[j]-=x.q[j];
    }
    if(!detail::ok(out.v)||!detail::ok(out.p)||!detail::ok(out.q)||!detail::ok(out.net_ml))
        throw std::runtime_error("Nonfinite phase observable tangent");
    return out;
}
inline Vector incidence(const Config& cfg,const Vector& q){
    Vector out(cfg.nodes.size());
    for(std::size_t j=0;j<q.size();++j){
        const auto& b=cfg.branches[j];out[b.from]-=q[j];out[b.to]+=q[j];
    }
    return out;
}
inline Matrix jacobian(const Config& cfg,std::size_t k){
    const auto n=cfg.nodes.size();auto a=detail::zeros(n,n);
    const auto& s=cfg.phases[k];
    for(std::size_t j=0;j<cfg.branches.size();++j){
        if(!s.open[j])continue;
        const auto& b=cfg.branches[j];
        const double f=1./b.resistance/s.storage[b.from].compliance;
        const double t=1./b.resistance/s.storage[b.to].compliance;
        a[b.from][b.from]-=f;a[b.from][b.to]+=t;
        a[b.to][b.from]+=f;a[b.to][b.to]-=t;
    }
    return a;
}
inline Vector direct(const Config& cfg,std::size_t k,const State& x,const Parameter& p){
    return incidence(cfg,observe(cfg,k,x,Vector(cfg.nodes.size()),Vector(cfg.branches.size()),p).q);
}
} // namespace tangent_detail

// Uses the already qualified discrete fixed-point derivative as initial history,
// then independently differentiates each theta balance using the base solver's
// accepted states. No finite differences in this API. A callback may receive
// partial results before an exception; certify results only on successful return.
inline PeriodicObservableTangent periodic_observable_tangent(
        const Network& network,double inventory_ml,const Grid& grid,
        const Parameter& param,const TangentObserver& observer={}){
    using namespace tangent_detail;
    const auto seed=network.periodic_tangent(inventory_ml,grid,param);
    const auto& cfg=network.config();
    const auto n=cfg.nodes.size(),m=cfg.branches.size();
    const double th=detail::theta(grid.scheme);
    Vector dv=seed.initial_volume,net(m);
    Matrix lhs_inverse,advance;
    std::size_t active=all_phases;
    double last_time=0.,h=0.;
    unsigned count=0;
    State previous;
    ObservableTangent prior;
    PeriodicObservableTangent result;
    const auto audit=[&](const ObservableTangent& a){
        const double err=std::abs(detail::sum(a.v));
        result.max_inventory_tangent_ml=std::max(result.max_inventory_tangent_ml,err);
        if(!detail::ok(err)||err>2e-8*(1.+detail::maxabs(a.v)))
            throw std::runtime_error("Phase tangent inventory failed");
    };
    result.base=network.periodic(inventory_ml,grid,[&](std::size_t k,double t,const State& x){
        if(k!=active){
            if(active!=all_phases){
                if(k!=active+1||count!=grid.steps[active]||t!=last_time||x.v!=previous.v)
                    throw std::runtime_error("Unexpected scheduled tangent reset");
            }
            active=k;count=0;
            h=cfg.phases[k].duration_s/static_cast<double>(grid.steps[k]);
            const auto a=jacobian(cfg,k),I=detail::eye(n);
            lhs_inverse=detail::solve(detail::add(I,a,-th*h),I);
            advance=detail::mul(lhs_inverse,detail::add(I,a,(1.-th)*h));
            prior=observe(cfg,k,x,dv,net,param);
            if(k==0)result.initial=prior;
        }else{
            ++count;
            if(count>grid.steps[k]||!(t>last_time)||
               std::abs((t-last_time)-h)>2e-12*(1.+std::abs(t)))
                throw std::runtime_error("Unexpected fixed phase tangent step");
            const auto g0=direct(cfg,k,previous,param),g1=direct(cfg,k,x,param);
            Vector rhs(n);
            for(std::size_t i=0;i<n;++i)rhs[i]=h*((1.-th)*g0[i]+th*g1[i]);
            auto next=detail::apply(advance,dv);
            const auto forcing=detail::apply(lhs_inverse,rhs);
            for(std::size_t i=0;i<n;++i)next[i]+=forcing[i];
            auto current=observe(cfg,k,x,next,net,param);
            Vector dn(m);
            for(std::size_t j=0;j<m;++j){
                dn[j]=h*((1.-th)*prior.q[j]+th*current.q[j]);net[j]+=dn[j];
            }
            const auto expected=incidence(cfg,dn);
            for(std::size_t i=0;i<n;++i){
                const double defect=std::abs(next[i]-dv[i]-expected[i]);
                result.max_step_tangent_balance_ml=std::max(result.max_step_tangent_balance_ml,defect);
                if(!detail::ok(defect)||defect>2e-10*(1.+std::abs(next[i])+std::abs(dv[i])+std::abs(expected[i])))
                    throw std::runtime_error("Phase tangent step transport mismatch");
            }
            if(!detail::ok(net))throw std::runtime_error("Nonfinite tangent transport ledger");
            dv=std::move(next);current.net_ml=net;prior=std::move(current);
        }
        audit(prior);
        if(observer)observer(k,t,x,prior);
        previous=x;last_time=t;
    });
    if(active!=cfg.phases.size()-1||count!=grid.steps.back())
        throw std::runtime_error("Incomplete phase tangent trajectory");
    result.end=prior;
    const auto net_balance=incidence(cfg,net);
    for(std::size_t i=0;i<n;++i){
        const double defect=std::abs(dv[i]-seed.initial_volume[i]-net_balance[i]);
        result.max_cycle_tangent_balance_ml=std::max(result.max_cycle_tangent_balance_ml,defect);
        result.closure_tangent_ml=std::max({result.closure_tangent_ml,
            std::abs(dv[i]-seed.initial_volume[i]),std::abs(dv[i]-seed.end_volume[i])});
    }
    if(!detail::ok(result.max_cycle_tangent_balance_ml)||!detail::ok(result.closure_tangent_ml)||
       std::max(result.max_cycle_tangent_balance_ml,result.closure_tangent_ml)>
         2e-8*(1.+detail::maxabs(dv)+detail::maxabs(seed.initial_volume)))
        throw std::runtime_error("Phase tangent cycle closure or transport failed");
    return result;
}
} // namespace eon::cardio::phase
