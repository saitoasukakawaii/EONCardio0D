#pragma once
#include <eoncardio0d/experimental/phase_inverse.hpp>
#include <eoncardio0d/experimental/phase_identifiability.hpp>
#include <eonopt/trust_newton.hpp>
#include <cmath>
#include <optional>
#include <stdexcept>
#include <utility>

namespace eon::cardio::phase {

struct GaussNewtonEvaluation {
    InverseEvaluation inverse;
    Matrix weighted_jacobian;
    RankReport data_rank;
};

// J is the weighted observable Jacobian in the dimensionless inverse
// coordinates. Apply J^T(J d) + diag(prior_penalty)d without forming the
// normal matrix. The residual second derivatives are deliberately omitted.
inline Vector phase_gauss_newton_action(const Matrix& j,const Vector& penalty,
                                        const Vector& direction){
    const auto n=direction.size();
    if(n==0||n>64||j.empty()||j.size()>16||penalty.size()!=n||
       !detail::ok(direction)||!detail::ok(penalty))
        throw std::invalid_argument("Invalid phase Gauss-Newton action dimensions");
    Vector out(n);
    for(std::size_t k=0;k<n;++k){
        if(penalty[k]<0.)throw std::invalid_argument("Negative Gauss-Newton penalty");
        out[k]=penalty[k]*direction[k];
    }
    for(const auto& row:j){
        if(row.size()!=n||!detail::ok(row))
            throw std::invalid_argument("Invalid phase Gauss-Newton Jacobian row");
        const double inner=adjoint_detail::dot(row,direction);
        for(std::size_t k=0;k<n;++k)out[k]+=row[k]*inner;
    }
    if(!detail::ok(out))throw std::runtime_error("Nonfinite phase Gauss-Newton action");
    return out;
}

class PhaseGaussNewtonProblem {
    PhaseInverseProblem model_;
    double inventory_;
    Grid grid_;
    Objective training_;
    std::vector<SensitivityCoordinate> coordinates_;
    std::vector<SensitivityObservation> observations_;
    Vector penalty_;
public:
    PhaseGaussNewtonProblem(const Network& base,double inventory,Grid grid,
                            std::vector<InverseVariable> variables,Objective training)
        :model_(base,inventory,grid,std::move(variables),training),inventory_(inventory),
         grid_(std::move(grid)),training_(std::move(training)){
        if(training_.name.empty()||training_.terms.empty()||training_.terms.size()>16)
            throw std::invalid_argument("Gauss-Newton requires 1-16 training observations");
        for(const auto& v:model_.variables()){
            coordinates_.push_back({v.parameter,v.scale});
            penalty_.push_back(v.penalty);
        }
        for(const auto& t:training_.terms){
            if(!detail::ok(t.target))throw std::invalid_argument("Nonfinite training target");
            observations_.push_back({t.phase,t.step,t.kind,t.index,t.weight});
        }
    }
    const std::vector<InverseVariable>& variables() const noexcept{return model_.variables();}
    const Vector& penalty() const noexcept{return penalty_;}
    Vector initial() const{return model_.initial();}

    // One periodic primal orbit and adjoint rows, shared by the objective,
    // gradient, diagnostic data rank and all subsequent curvature actions.
    // This avoids an extra aggregate adjoint or parameter finite differences.
    GaussNewtonEvaluation evaluate(const Vector& z) const{
        GaussNewtonEvaluation out;
        out.inverse.config=model_.config_at(z);
        auto data=periodic_identifiability(Network(out.inverse.config),inventory_,grid_,
                                           coordinates_,observations_);
        out.inverse.gradient=Vector(z.size());
        for(std::size_t i=0;i<training_.terms.size();++i){
            const auto& t=training_.terms[i];
            const double residual=std::sqrt(t.weight)*(data.observations.at(i)-t.target);
            out.inverse.data_loss+=.5*residual*residual;
            for(std::size_t k=0;k<z.size();++k)
                out.inverse.gradient[k]+=data.weighted_jacobian.at(i).at(k)*residual;
        }
        for(std::size_t k=0;k<z.size();++k){
            const auto& v=variables()[k];
            if(v.penalty>0.){
                const double delta=z[k]-v.prior;
                out.inverse.regularization_loss+=.5*v.penalty*delta*delta;
                out.inverse.gradient[k]+=v.penalty*delta;
            }
        }
        if(!detail::ok(out.inverse.objective())||!detail::ok(out.inverse.gradient))
            throw std::runtime_error("Nonfinite phase Gauss-Newton evaluation");
        out.weighted_jacobian=std::move(data.weighted_jacobian);
        out.data_rank=std::move(data.rank);
        return out;
    }
};

struct PhaseTrustResult {
    eonopt::TrustResult trust;
    GaussNewtonEvaluation evaluation;
    std::size_t native_evaluations=0,curvature_actions=0;
    double independent_projected_gradient=0.;
    bool stationary=false;
    bool accepted() const noexcept{
        return trust.stop==eonopt::TrustStop::stationary&&stationary;
    }
};

namespace phase_trust_detail {
struct Snapshot {
    Vector coordinates;
    GaussNewtonEvaluation value;
};
}

// EONOpt owns the box-constrained trust-region/Steihaug-CG algorithm.
// The callback retains the last trial and the current curvature base
// separately: a lower-cost trial may still be rejected by the trust ratio.
// Never substitute the globally lowest evaluated trial for trust.x.
inline PhaseTrustResult fit_phase_eonopt_trust(const PhaseGaussNewtonProblem& problem,
                                               const eonopt::TrustOptions& options={}){
    if(options.max_evaluations==0||options.max_evaluations>4096||
       options.max_iterations==0||options.max_iterations>1000||
       options.max_actions==0||options.max_actions>50000||
       options.max_cg_iterations==0||options.max_cg_iterations>128)
        throw std::invalid_argument("Phase trust-region work budget exceeded");
    Vector lo,hi;
    for(const auto& v:problem.variables()){lo.push_back(v.lower);hi.push_back(v.upper);}
    std::optional<phase_trust_detail::Snapshot> latest,active;
    std::size_t evaluations=0,actions=0;
    const auto fg=[&](const Vector& z,Vector& gradient){
        ++evaluations;
        auto value=problem.evaluate(z);
        gradient=value.inverse.gradient;
        const double objective=value.inverse.objective();
        latest=phase_trust_detail::Snapshot{z,std::move(value)};
        return objective;
    };
    const auto hv=[&](const Vector& z,const Vector& direction){
        ++actions;
        if(latest&&latest->coordinates==z){
            active=std::move(latest);
            latest.reset();
        }
        if(!active||active->coordinates!=z)
            throw std::runtime_error("Missing accepted Gauss-Newton curvature base");
        return phase_gauss_newton_action(active->value.weighted_jacobian,
                                         problem.penalty(),direction);
    };
    auto trust=eonopt::trust_newton(fg,hv,problem.initial(),lo,hi,options);
    auto* retained=latest&&latest->coordinates==trust.x?&*latest:
                   active&&active->coordinates==trust.x?&*active:nullptr;
    if(!retained||trust.evaluations!=evaluations||trust.actions!=actions||
       retained->value.inverse.objective()!=trust.value||
       retained->value.inverse.gradient!=trust.gradient)
        throw std::runtime_error("Phase trust result does not match the native evaluation");
    PhaseTrustResult out;
    out.evaluation=std::move(retained->value);
    out.native_evaluations=evaluations;out.curvature_actions=actions;
    // Reconstruct the KKT residual separately from EONOpt's stop reason.
    const auto projected=inverse_detail::projected(trust.x,trust.gradient,1.,problem.variables());
    out.independent_projected_gradient=detail::maxabs(inverse_detail::difference(trust.x,projected));
    if(!detail::ok(out.independent_projected_gradient))
        throw std::runtime_error("Nonfinite phase trust stationarity measure");
    out.stationary=out.independent_projected_gradient<=options.gradient_tolerance;
    out.trust=std::move(trust);
    return out;
}
} // namespace eon::cardio::phase
