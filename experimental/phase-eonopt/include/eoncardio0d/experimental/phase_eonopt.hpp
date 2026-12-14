#pragma once
#include <eoncardio0d/experimental/phase_inverse.hpp>
#include <eonopt/core.hpp>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace eon::cardio::phase {

struct EonOptInverseOptions {
    eonopt::OptimizeOptions search{1000,.25,1e-8};
    double stationarity_tolerance=1e-6;
};
struct EonOptInverseResult {
    eonopt::OptimizeResult search;
    InverseEvaluation evaluation;
    double projected_gradient_inf=0.;
    bool stationary=false;
    bool accepted() const noexcept {
        return search.stop==eonopt::StopReason::converged&&stationary;
    }
};

// The EONOpt physical coordinates are already the dimensionless z of
// PhaseInverseProblem. Do not apply a second logarithmic transform.
// EONOpt performs coordinate pattern search; the returned exact adjoint
// gradient independently tests stationarity. Mesh convergence alone is
// not a KKT certificate. Every objective call evaluates the native inverse
// problem once, and invalid periodic states fail closed.
inline EonOptInverseResult fit_phase_eonopt(const PhaseInverseProblem& problem,
                                          const EonOptInverseOptions& options={}){
    if(options.search.max_evaluations==0||options.search.max_evaluations>4096||
       !detail::ok(options.stationarity_tolerance)||options.stationarity_tolerance<=0.)
        throw std::invalid_argument("Invalid EONOpt inverse options");
    const auto& vars=problem.variables();
    std::vector<eonopt::Parameter> parameters;
    for(std::size_t j=0;j<vars.size();++j)
        parameters.push_back({"z_"+std::to_string(j),vars[j].lower,vars[j].upper,eonopt::Scale::linear});
    const eonopt::ParameterSpace space(std::move(parameters));
    Vector best_coordinates;
    InverseEvaluation best_evaluation;
    bool have_best=false;
    std::size_t native_calls=0;
    const auto objective=[&](const eonopt::Vector& coordinates){
        ++native_calls;
        auto evaluation=problem.evaluate(coordinates);
        const double value=evaluation.objective();
        if(!have_best||value<best_evaluation.objective()){
            best_coordinates=coordinates;
            best_evaluation=std::move(evaluation);
            have_best=true;
        }
        return value;
    };
    auto search=eonopt::pattern_search(space,objective,problem.initial(),options.search);
    // The native EONOpt algorithm retains the first strict best poll.
    // Preserve that exact native evaluation; do not perform an extra
    // unbudgeted solve or silently use a mismatched evaluation.
    if(!have_best||search.evaluations!=native_calls||
       search.parameters!=best_coordinates||search.objective!=best_evaluation.objective())
        throw std::runtime_error("EONOpt result and accepted evaluation disagree");
    EonOptInverseResult result;
    result.search=std::move(search);
    result.evaluation=std::move(best_evaluation);
    const auto projected=inverse_detail::projected(result.search.parameters,
        result.evaluation.gradient,1.,vars);
    result.projected_gradient_inf=detail::maxabs(
        inverse_detail::difference(result.search.parameters,projected));
    if(!detail::ok(result.projected_gradient_inf))
        throw std::runtime_error("Nonfinite EONOpt projected gradient");
    result.stationary=result.projected_gradient_inf<=options.stationarity_tolerance;
    return result;
}
} // namespace eon::cardio::phase
