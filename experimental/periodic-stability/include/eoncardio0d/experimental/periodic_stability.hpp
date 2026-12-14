#pragma once
#include <eoncardio0d/experimental/config_adapter.hpp>
#include <numeric>

namespace eon::cardio::experimental {

// Smooth affine, fixed-phase BE return map only. No valve saltation,
// delayed-feedback state, variable-rate event-time derivative, adaptive
// schedule derivative, or clinical stability claim.
struct PeriodicStabilityResult {
    std::vector<std::string> coordinates;
    Matrix monodromy;
    Vector initial,returned,periodic_initial,periodic_returned;
    double period_s=0.,return_error=0.,inventory_error_ml=0.,tangent_inventory_error=0.;
    std::size_t steps=0,removed_inventory_modes=0;
    bool fixed_point_verified=false;
};
inline PeriodicStabilityResult affine_periodic_stability(const Config& cfg,std::size_t steps){
    if(!steps||steps>4096||cfg.nodes.size()+cfg.branches.size()>64||
       !cfg.hearts.empty()||!cfg.diaphragms.empty()||!cfg.coronary.empty())
        throw std::invalid_argument("Unsupported stability size or coupled mechanics");
    for(const auto& n:cfg.nodes)
        if((n.activation!=Activation::passive&&n.activation!=Activation::cosine&&
            n.activation!=Activation::pressure&&n.activation!=Activation::junction)||
           n.beta!=0||n.s!=0||n.slope!=0||n.qsource!=0)
            throw std::invalid_argument("Stability requires independent affine storage and no injection");
    for(const auto& b:cfg.branches)
        if(b.valve||b.dynamic_valve||b.bed||b.cq!=0||b.k!=0)
            throw std::invalid_argument("Stability excludes nonsmooth/nonlinear branches");
    const auto net=from_config(cfg);
    const auto sys=net.system();
    const auto initial=net.initial();
    const auto N=net.names().size();
    const double T=60./cfg.hr;
    if(!std::isfinite(T)||T<=0)throw std::invalid_argument("Invalid nominal period");
    // One connected network. Remove the known conserved inventory mode
    // only in a closed domain; disconnected components need a separate
    // invariant analysis rather than a misleading neutral eigenvalue.
    std::vector<std::size_t> parent(cfg.nodes.size());std::iota(parent.begin(),parent.end(),0);
    const auto find=[&](std::size_t i){while(parent[i]!=i)i=parent[i];return i;};
    const auto node=[&](const std::string& name){
        const auto i=std::find_if(cfg.nodes.begin(),cfg.nodes.end(),[&](const Node& n){return n.name==name;});
        if(i==cfg.nodes.end())throw std::invalid_argument("Missing branch endpoint");
        return static_cast<std::size_t>(i-cfg.nodes.begin());
    };
    for(const auto& b:cfg.branches)parent[find(node(b.from))]=find(node(b.to));
    for(std::size_t i=1;i<parent.size();++i)
        if(find(i)!=find(0))throw std::invalid_argument("Disconnected stability network");
    const bool closed=std::none_of(cfg.nodes.begin(),cfg.nodes.end(),[](const Node& n){return n.activation==Activation::pressure;});
    std::vector<std::size_t> storage,physical;
    Vector mass(N,0.);
    for(const auto& n:cfg.nodes)if(n.activation!=Activation::pressure&&n.activation!=Activation::junction){
        const auto k=net.dof("V_"+n.name);storage.push_back(k);physical.push_back(k);mass[k]=1.;
    }
    for(const auto& b:cfg.branches)if(b.l>0){
        const auto k=net.dof("Q_"+canonical_branch(b.name));physical.push_back(k);mass[k]=b.l;
    }
    if(storage.empty()||physical.empty())throw std::invalid_argument("Stability requires blood storage");
    const auto ledger=net.dof("external_net_ml");mass[ledger]=1.;
    const auto pivot=closed?storage.back():N;
    std::vector<std::size_t> free;
    for(auto k:physical)if(k!=pivot)free.push_back(k);
    if(free.empty())throw std::invalid_argument("No free physical perturbation coordinates");
    const auto d=free.size();
    Matrix sensitivities(d,Vector(N,0.));
    PeriodicStabilityResult out;out.period_s=T;out.steps=steps;out.removed_inventory_modes=closed?1u:0u;
    for(std::size_t j=0;j<d;++j){
        const auto k=free[j];out.coordinates.push_back(net.names()[k]);out.initial.push_back(initial.x[k]);
        sensitivities[j][k]=1.;
        if(closed&&std::find(storage.begin(),storage.end(),k)!=storage.end())sensitivities[j][pivot]=-1.;
    }
    const double inv0=net.inventory(initial)-net.external_volume(initial);
    auto state=initial;
    for(std::size_t i=1;i<=steps;++i){
        const double t=T*(static_cast<double>(i)/static_cast<double>(steps)),h=t-state.time_s;
        const auto next=implicit_step(sys,t,state);
        const auto J=sys.jacobian(t,next.x,next.xdot,1./h);
        for(auto& s:sensitivities){
            auto rhs=s;for(std::size_t k=0;k<N;++k)rhs[k]*=mass[k]/h;
            s=implicit_detail::linear_solve(J,std::move(rhs));
            if(closed){
                double total=0.;for(auto k:storage)total+=s[k];
                out.tangent_inventory_error=std::max(out.tangent_inventory_error,std::abs(total));
            }
        }
        out.inventory_error_ml=std::max(out.inventory_error_ml,
            std::abs(net.inventory(next)-net.external_volume(next)-inv0));
        state=next;
    }
    out.monodromy.assign(d,Vector(d));
    for(std::size_t i=0;i<d;++i){
        out.returned.push_back(state.x[free[i]]);
        for(std::size_t j=0;j<d;++j)out.monodromy[i][j]=sensitivities[j][free[i]];
    }
    if(out.inventory_error_ml>1e-7||out.tangent_inventory_error>1e-8)
        throw SolveFailure("Return-map conservation failed");
    // The affine derivative is independent of the base trajectory. Solve
    // (I-M) delta = P(y0)-y0 on the same invariant leaf, then verify the
    // actual native BE trajectory at y0+delta. No fixed-point acceptance
    // if singular, nonphysical or numerically inconsistent.
    try{
        Matrix lhs=out.monodromy;Vector rhs(d);
        for(std::size_t i=0;i<d;++i){
            rhs[i]=out.returned[i]-out.initial[i];
            for(std::size_t j=0;j<d;++j)lhs[i][j]=(i==j?1.:0.)-lhs[i][j];
        }
        const auto delta=implicit_detail::linear_solve(std::move(lhs),std::move(rhs));
        auto x=initial.x;
        for(std::size_t j=0;j<d;++j){
            const auto k=free[j];x[k]+=delta[j];
            if(closed&&std::find(storage.begin(),storage.end(),k)!=storage.end())x[pivot]-=delta[j];
        }
        for(auto k:storage)if(!(x[k]>0))throw SolveFailure("Nonpositive periodic storage");
        auto periodic=consistent_initial(sys,0,x,initial.xdot);
        const auto start=periodic;
        for(std::size_t i=1;i<=steps;++i){
            periodic=implicit_step(sys,T*(static_cast<double>(i)/static_cast<double>(steps)),periodic);
            for(auto k:storage)if(!(periodic.x[k]>0))throw SolveFailure("Nonpositive periodic trajectory");
            out.inventory_error_ml=std::max(out.inventory_error_ml,
                std::abs(net.inventory(periodic)-net.external_volume(periodic)-
                         (net.inventory(start)-net.external_volume(start))));
        }
        // Verify all physical coordinates, including the eliminated
        // inventory pivot, not merely the independent return vector.
        for(auto k:physical)out.return_error=std::max(out.return_error,
            std::abs(periodic.x[k]-start.x[k])/(1.+std::max(std::abs(periodic.x[k]),std::abs(start.x[k]))));
        for(auto k:free){out.periodic_initial.push_back(start.x[k]);out.periodic_returned.push_back(periodic.x[k]);}
        out.fixed_point_verified=out.return_error<=1e-8&&out.inventory_error_ml<=1e-7;
    }catch(const SolveFailure&){out.fixed_point_verified=false;}
    return out;
}
}
