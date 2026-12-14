#pragma once
#include <eoncardio0d/experimental/native_trajectory.hpp>

namespace eon::cardio::experimental {

// Dense fixed-phase shooting reference. The caller supplies an affine
// independent-history chart, including any conserved-volume constraint.
// No arbitrary phase shift, hidden continuation or adaptive time grid.
struct NativeShootingOptions {
    double closure_tolerance=1e-9,chart_tolerance=1e-8,linear_tolerance=1e-9;
    unsigned max_iterations=20,max_backtracks=12;
};
struct NativeShootingResult {
    NativeTrajectory trajectory;
    NativePeriodMap period_map;
    Vector reduced_update,residual_history;
    Matrix reduced_parameter,initial_parameter;
    unsigned iterations=0,evaluations=0,rejected_trials=0;
};

inline NativeShootingResult native_periodic_shooting(const Config& cfg,
        const HybridNetwork::State& seed,const std::vector<NativeRequest>& requests,
        const Matrix& basis,const Matrix& left_inverse,
        const std::vector<BEParameter>& parameters={},
        const NativeShootingOptions& control={},const NewtonOptions& options={}){
    using namespace trajectory_detail;
    const auto d=left_inverse.size();
    const double period=60./cfg.hr,t0=seed.value.time_s;
    const auto valid_tol=[](double x){return std::isfinite(x)&&x>0.&&x<=1e-4;};
    if(cfg.rk4||!std::isfinite(period)||period<=0.||!std::isfinite(t0)||t0<0.||
       !std::isfinite(t0+period)||t0+period<=t0||requests.empty()||requests.size()>1000||
       d==0||d>32||!valid_tol(control.closure_tolerance)||!valid_tol(control.chart_tolerance)||
       !valid_tol(control.linear_tolerance)||control.max_iterations==0||control.max_iterations>100||
       control.max_backtracks==0||control.max_backtracks>24||
       !std::isfinite(requests.back().end)||
       std::abs((requests.back().end-t0)-period)>1e-11*period)
        throw std::invalid_argument("Invalid fixed-HR shooting controls or one-beat grid");
    double last=t0;
    for(const auto& r:requests){
        if(r.kind!=NativeRequestKind::smooth||!r.branch.empty()||!r.event.empty()||
           !std::isfinite(r.end)||r.end<=last)
            throw std::invalid_argument("Shooting currently requires a strictly increasing smooth BE grid");
        last=r.end;
    }
    // This stage is restricted to the known fixed-HR affine storage laws.
    // The native tangent independently checks the remaining topology.
    for(const auto& node:cfg.nodes)
        if(node.activation!=Activation::passive&&node.activation!=Activation::cosine&&
           node.activation!=Activation::pressure&&node.activation!=Activation::junction)
            throw std::invalid_argument("Unsupported periodic shooting forcing");
    HybridNetwork net(cfg);
    const auto n=net.names().size(),m=parameters.size();
    if(d>n||seed.value.x.size()!=n||seed.value.xdot.size()!=n||
       !implicit_detail::finite(seed.value.x)||!implicit_detail::finite(seed.value.xdot))
        throw std::invalid_argument("Invalid shooting seed layout");
    for(const auto& p:parameters)
        if(p.kind!=BEParameterKind::resistance&&p.kind!=BEParameterKind::prescribed_pressure&&
           p.kind!=BEParameterKind::leaflet_kp)
            throw std::invalid_argument("Unsupported shooting parameter");
    shape(basis,n,d);shape(left_inverse,d,n);
    const auto origin=HybridBETangent::consistent(net,seed,parameters,options);
    if(origin.coordinates!=net.names()||origin.differential.size()!=n)
        throw SolveFailure("Invalid shooting consistency layout");
    const auto& mask=origin.differential;
    const auto physical=[&](std::size_t i){
        return mask[i]&&net.names()[i]!="external_net_ml";
    };
    for(std::size_t i=0;i<n;++i)if(!physical(i))
        for(std::size_t j=0;j<d;++j)
            if(basis[i][j]!=0.||left_inverse[j][i]!=0.)
                throw std::invalid_argument("Shooting chart includes algebraic or exchange-ledger coordinate");
    const auto identity=multiply(left_inverse,basis,d);
    for(std::size_t i=0;i<d;++i)for(std::size_t j=0;j<d;++j)
        if(!close(identity[i][j],i==j?1.:0.,control.chart_tolerance))
            throw std::invalid_argument("Shooting chart has no valid left inverse");

    struct Trial {
        HybridBETangent::Consistency consistent;
        NativeTrajectory trajectory;
        NativePeriodMap projected;
        Vector residual;
        double error=0.;
    };
    NativeShootingResult result;
    auto evaluate=[&](const Vector& y){
        ++result.evaluations;
        if(y.size()!=d||!implicit_detail::finite(y))
            throw SolveFailure("Invalid shooting correction");
        auto history=origin.accepted;
        // Always start from the same immutable origin and absolute phase.
        for(std::size_t i=0;i<n;++i)
            for(std::size_t j=0;j<d;++j)history.value.x[i]+=basis[i][j]*y[j];
        if(!implicit_detail::finite(history.value.x))
            throw SolveFailure("Nonfinite shooting history");
        Trial q;
        q.consistent=HybridBETangent::consistent(net,history,parameters,options);
        q.trajectory=native_trajectory(net,q.consistent.accepted,requests,parameters,1e-11,options);
        const auto& t=q.trajectory;
        if(t.coordinates!=net.names()||t.differential!=mask||t.initial.modes!=t.final.modes)
            throw SolveFailure("Shooting chart or phase mode changed");
        Matrix defect(n,Vector(1));
        for(std::size_t i=0;i<n;++i){
            if(net.names()[i]=="external_net_ml")continue;
            const double a=t.initial.value.x[i],b=t.final.value.x[i],delta=b-a;
            if(!std::isfinite(delta))throw SolveFailure("Nonfinite shooting closure");
            q.error=std::max(q.error,std::abs(delta)/(1+std::max(std::abs(a),std::abs(b))));
            if(physical(i))defect[i][0]=delta;
        }
        const auto reduced=multiply(left_inverse,defect,1);
        const auto reconstructed=multiply(basis,reduced,1);
        const auto mapped=multiply(t.state,basis,d);
        q.projected.monodromy=multiply(left_inverse,mapped,d);
        q.projected.parameter=multiply(left_inverse,t.parameter,m);
        const auto projected=multiply(basis,q.projected.monodromy,d);
        const auto projected_p=multiply(basis,q.projected.parameter,m);
        for(std::size_t i=0;i<n;++i)if(physical(i)){
            if(!close(defect[i][0],reconstructed[i][0],control.chart_tolerance))
                throw SolveFailure("Shooting defect leaves the supplied invariant chart");
            for(std::size_t j=0;j<d;++j)
                if(!close(mapped[i][j],projected[i][j],control.chart_tolerance))
                    throw SolveFailure("Shooting tangent leaves the supplied invariant chart");
            for(std::size_t j=0;j<m;++j)
                if(!close(t.parameter[i][j],projected_p[i][j],control.chart_tolerance))
                    throw SolveFailure("Shooting parameter forcing leaves the supplied invariant chart");
        }
        for(const auto& row:reduced)q.residual.push_back(row[0]);
        return q;
    };

    Vector y(d);
    auto q=evaluate(y);
    result.residual_history.push_back(q.error);
    while(q.error>control.closure_tolerance){
        if(result.iterations>=control.max_iterations)
            throw SolveFailure("Periodic shooting did not converge");
        // (I-M) delta = Phi(x)-x. Reuse the checked reduced linear solve
        // with a single RHS; no regularization of a neutral direction.
        NativePeriodMap correction;
        correction.monodromy=q.projected.monodromy;
        for(double r:q.residual)correction.parameter.push_back(Vector{r});
        const auto delta=native_periodic_parameter(correction,control.linear_tolerance);
        bool accepted=false;
        double alpha=1.;
        for(unsigned j=0;j<control.max_backtracks;++j,alpha*=.5){
            auto next=y;
            for(std::size_t k=0;k<d;++k)next[k]+=alpha*delta[k][0];
            try{
                auto trial=evaluate(next);
                if(trial.error<=control.closure_tolerance||
                   trial.error<q.error*(1.-1e-4*alpha)){
                    y=std::move(next);q=std::move(trial);accepted=true;break;
                }
            }catch(const SolveFailure&){
                // Inadmissible trial: retain the previously accepted state.
            }
            ++result.rejected_trials;
        }
        if(!accepted)throw SolveFailure("Periodic shooting line search failed");
        ++result.iterations;
        result.residual_history.push_back(q.error);
    }
    // Require full physical/algebraic closure, not just a small projection.
    // Even an initially closed orbit must have a nonsingular reduced chart.
    result.period_map=native_period_map(q.trajectory,period,basis,left_inverse,
        std::min(control.closure_tolerance,control.chart_tolerance));
    result.reduced_parameter=native_periodic_parameter(result.period_map,control.linear_tolerance);
    // The reduced fixed point determines differential history. Restore
    // algebraic parameter dependence through consistent initialization.
    const auto history_parameter=multiply(basis,result.reduced_parameter,m);
    result.initial_parameter=multiply(q.consistent.state,history_parameter,m);
    add(result.initial_parameter,q.consistent.parameter,m);
    result.reduced_update=std::move(y);
    result.trajectory=std::move(q.trajectory);
    return result;
}

} // namespace eon::cardio::experimental
