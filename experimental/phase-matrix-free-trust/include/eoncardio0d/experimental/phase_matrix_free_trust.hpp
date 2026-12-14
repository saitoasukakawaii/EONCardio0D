#pragma once
#include <eoncardio0d/experimental/phase_inverse.hpp>
#include <eoncardio0d/experimental/phase_observation_operator.hpp>
#include <eonopt/trust_newton.hpp>
#include <memory>
#include <optional>
#include <utility>

namespace eon::cardio::phase {

struct MatrixFreeInverseEvaluation {
    InverseEvaluation inverse;
    Vector weighted_residuals;
    std::unique_ptr<const PhaseObservationOperator> observation_operator;
};

// One native periodic trajectory for each evaluated parameter point.
// The data objective, exact first derivative, and repeated Gauss-Newton
// actions use the same immutable trajectory. No observation Jacobian,
// normal matrix, or finite-difference columns are assembled.
class PhaseMatrixFreeInverseProblem {
    PhaseInverseProblem model_;
    double inventory_;
    Grid grid_;
    Objective training_;
    std::vector<SensitivityCoordinate> coordinates_;
    std::vector<SensitivityObservation> observations_;
    Vector penalty_;
public:
    PhaseMatrixFreeInverseProblem(const Network& base,double inventory,Grid grid,
                                  std::vector<InverseVariable> variables,Objective training)
        :model_(base,inventory,grid,std::move(variables),training),inventory_(inventory),
         grid_(std::move(grid)),training_(std::move(training)){
        const auto& c=base.config();
        if(training_.name.empty()||training_.terms.empty()||training_.terms.size()>4096||
           grid_.steps.size()!=c.phases.size())
            throw std::invalid_argument("Invalid matrix-free inverse dimensions");
        for(const auto& v:model_.variables()){
            coordinates_.push_back({v.parameter,v.scale});
            penalty_.push_back(v.penalty);
        }
        for(const auto& t:training_.terms){
            const bool storage=t.kind==ObservableKind::volume||t.kind==ObservableKind::pressure;
            const bool branch=t.kind==ObservableKind::flow||t.kind==ObservableKind::transport;
            if(t.phase>=grid_.steps.size()||t.step>grid_.steps[t.phase]||!(storage||branch)||
               t.index>=(storage?c.nodes.size():c.branches.size())||
               !detail::ok(t.target)||!detail::ok(t.weight)||t.weight<0.||
               t.loss!=LossKind::squared)
                throw std::invalid_argument("Invalid matrix-free training observation");
            observations_.push_back({t.phase,t.step,t.kind,t.index,t.weight});
        }
    }
    const std::vector<InverseVariable>& variables() const noexcept{return model_.variables();}
    const Vector& penalty() const noexcept{return penalty_;}
    Vector initial() const{return model_.initial();}

    MatrixFreeInverseEvaluation evaluate(const Vector& z) const{
        MatrixFreeInverseEvaluation out;
        out.inverse.config=model_.config_at(z);
        out.observation_operator=std::make_unique<PhaseObservationOperator>(
            Network(out.inverse.config),inventory_,grid_,coordinates_,observations_);
        const auto& values=out.observation_operator->values();
        out.weighted_residuals.resize(training_.terms.size());
        for(std::size_t i=0;i<training_.terms.size();++i){
            const auto& t=training_.terms[i];
            const double r=std::sqrt(t.weight)*(values.at(i)-t.target);
            out.weighted_residuals[i]=r;
            out.inverse.data_loss+=.5*r*r;
        }
        if(!detail::ok(out.weighted_residuals)||!detail::ok(out.inverse.data_loss))
            throw std::runtime_error("Nonfinite matrix-free weighted residual");
        out.inverse.gradient=out.observation_operator->apply_transpose(out.weighted_residuals);
        for(std::size_t j=0;j<z.size();++j){
            const auto& v=variables()[j];
            if(v.penalty>0.){
                const double delta=z[j]-v.prior;
                out.inverse.regularization_loss+=.5*v.penalty*delta*delta;
                out.inverse.gradient[j]+=v.penalty*delta;
            }
        }
        if(!detail::ok(out.inverse.objective())||!detail::ok(out.inverse.gradient))
            throw std::runtime_error("Nonfinite matrix-free inverse value or gradient");
        return out;
    }
};

struct PhaseMatrixFreeTrustResult {
    eonopt::TrustResult trust;
    InverseEvaluation evaluation;
    Vector predictions,weighted_residuals;
    // Counts are successful native adapter operations. Curvature actions
    // each use one Jd and one J^T w on an existing trajectory.
    std::size_t native_evaluations=0,primal_trajectories=0;
    std::size_t directional_actions=0,transpose_actions=0;
    double independent_projected_gradient=0.;
    bool stationary=false;
    bool accepted() const noexcept{
        return trust.stop==eonopt::TrustStop::stationary&&stationary;
    }
};

namespace matrix_free_trust_detail {
struct Snapshot {
    Vector coordinates;
    MatrixFreeInverseEvaluation value;
};
}

// EONOpt owns the box-constrained trust region and truncated CG. Keep
// separate accepted-curvature and latest-trial snapshots: rejecting a
// trial must never substitute its trajectory or gradient for trust.x.
// At most two completed parameter-point caches are retained by the adapter.
inline PhaseMatrixFreeTrustResult fit_phase_matrix_free_trust(
        const PhaseMatrixFreeInverseProblem& problem,const eonopt::TrustOptions& options={}){
    if(options.max_evaluations==0||options.max_evaluations>4096||
       options.max_iterations==0||options.max_iterations>1000||
       options.max_actions==0||options.max_actions>50000||
       options.max_cg_iterations==0||options.max_cg_iterations>128)
        throw std::invalid_argument("Matrix-free trust-region work budget exceeded");
    Vector lo,hi;
    for(const auto& v:problem.variables()){lo.push_back(v.lower);hi.push_back(v.upper);}
    std::optional<matrix_free_trust_detail::Snapshot> latest,active;
    std::size_t evaluations=0,primal_trajectories=0,directional_actions=0,transpose_actions=0;
    const auto fg=[&](const Vector& z,Vector& gradient){
        // Release any previous rejected trial before building the next
        // one. An accepted curvature snapshot stays alive in active.
        latest.reset();
        auto value=problem.evaluate(z);
        ++evaluations;++primal_trajectories;++transpose_actions;
        gradient=value.inverse.gradient;
        const double objective=value.inverse.objective();
        latest.emplace(matrix_free_trust_detail::Snapshot{z,std::move(value)});
        return objective;
    };
    const auto hv=[&](const Vector& z,const Vector& direction){
        if(latest&&latest->coordinates==z){
            active=std::move(latest);
            latest.reset();
        }
        if(!active||active->coordinates!=z||!active->value.observation_operator)
            throw std::runtime_error("Missing accepted matrix-free curvature trajectory");
        const auto& op=*active->value.observation_operator;
        auto result=op.apply_transpose(op.apply(direction));
        ++directional_actions;++transpose_actions;
        for(std::size_t j=0;j<result.size();++j)result[j]+=problem.penalty()[j]*direction[j];
        if(!detail::ok(result))throw std::runtime_error("Nonfinite matrix-free Gauss-Newton action");
        return result;
    };
    auto trust=eonopt::trust_newton(fg,hv,problem.initial(),lo,hi,options);
    auto* retained=latest&&latest->coordinates==trust.x?&*latest:
                   active&&active->coordinates==trust.x?&*active:nullptr;
    if(!retained||!retained->value.observation_operator||
       trust.evaluations!=evaluations||primal_trajectories!=evaluations||
       trust.actions!=directional_actions||transpose_actions!=evaluations+directional_actions||
       retained->value.inverse.objective()!=trust.value||
       retained->value.inverse.gradient!=trust.gradient)
        throw std::runtime_error("Matrix-free trust result and native trajectory disagree");
    PhaseMatrixFreeTrustResult out;
    out.evaluation=std::move(retained->value.inverse);
    out.predictions=retained->value.observation_operator->values();
    out.weighted_residuals=std::move(retained->value.weighted_residuals);
    out.native_evaluations=evaluations;out.primal_trajectories=primal_trajectories;
    out.directional_actions=directional_actions;out.transpose_actions=transpose_actions;
    // Recompute the first-order box KKT mapping independently. Optimizer
    // convergence is not a data-rank or uniqueness certificate.
    const auto projected=inverse_detail::projected(trust.x,trust.gradient,1.,problem.variables());
    out.independent_projected_gradient=detail::maxabs(inverse_detail::difference(trust.x,projected));
    if(!detail::ok(out.independent_projected_gradient))
        throw std::runtime_error("Nonfinite matrix-free stationarity");
    out.stationary=out.independent_projected_gradient<=options.gradient_tolerance;
    out.trust=std::move(trust);
    return out;
}
} // namespace eon::cardio::phase
