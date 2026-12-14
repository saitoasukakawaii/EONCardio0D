#pragma once
#include <eoncardio0d/experimental/phase_inverse.hpp>
#include <eoncardio0d/experimental/phase_identifiability.hpp>
#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace eon::cardio::phase {

struct InverseDiagnostics {
    InverseResult fit;
    PhaseIdentifiability initial_data,final_data;
    Vector training_residuals,holdout_predictions,holdout_residuals;
    double holdout_loss=0.;
};

namespace inverse_diagnostics_detail {
inline void validate_term(const Config& c,const Grid& grid,const ObjectiveTerm& t){
    const bool storage=t.kind==ObservableKind::volume||t.kind==ObservableKind::pressure;
    const bool branch=t.kind==ObservableKind::flow||t.kind==ObservableKind::transport;
    if(t.phase>=c.phases.size()||t.phase>=grid.steps.size()||t.step>grid.steps[t.phase]||
       !(storage||branch)||t.index>=(storage?c.nodes.size():c.branches.size())||
       t.loss!=LossKind::squared||!detail::ok(t.target)||!detail::ok(t.weight)||t.weight<0.)
        throw std::invalid_argument("Invalid diagnostic observation");
}

// Each batch respects the accepted adjoint's sixteen-objective work limit.
// Rank is recomputed from the entire weighted matrix, not from batch ranks.
inline PhaseIdentifiability data_rank(const Network& network,double inventory,const Grid& grid,
        const std::vector<SensitivityCoordinate>& coordinates,
        const std::vector<SensitivityObservation>& observations,const RankOptions& rank_options){
    PhaseIdentifiability result;
    constexpr std::size_t batch_size=16;
    for(std::size_t start=0;start<observations.size();start+=batch_size){
        const auto end=std::min(start+batch_size,observations.size());
        std::vector<SensitivityObservation> batch;
        for(std::size_t i=start;i<end;++i)batch.push_back(observations[i]);
        const auto part=periodic_identifiability(network,inventory,grid,coordinates,batch,rank_options);
        result.observations.insert(result.observations.end(),part.observations.begin(),part.observations.end());
        result.weighted_jacobian.insert(result.weighted_jacobian.end(),
                                       part.weighted_jacobian.begin(),part.weighted_jacobian.end());
    }
    result.rank=sensitivity_rank(result.weighted_jacobian,rank_options);
    return result;
}

// Holdouts never enter the objective or the training data Jacobian.
// Recover them using a native primal callback, not adjoint derivatives.
inline Vector primal_observations(const Network& network,double inventory,const Grid& grid,
                                  const std::vector<ObjectiveTerm>& terms){
    if(terms.empty())return {};
    const auto& c=network.config();
    const double theta=detail::theta(grid.scheme);
    Vector result(terms.size()),integral(c.branches.size()),previous;
    std::vector<bool> seen(terms.size(),false);
    std::size_t phase=all_phases;
    unsigned step=0;
    const auto orbit=network.periodic(inventory,grid,[&](std::size_t k,double,const State& state){
        if(k!=phase){phase=k;step=0;}
        else{
            ++step;
            const double h=c.phases[k].duration_s/static_cast<double>(grid.steps[k]);
            for(std::size_t j=0;j<integral.size();++j)
                integral[j]+=h*((1.-theta)*previous[j]+theta*state.q[j]);
        }
        previous=state.q;
        for(std::size_t i=0;i<terms.size();++i){
            const auto& t=terms[i];
            if(t.phase!=k||t.step!=step)continue;
            if(seen[i])throw std::runtime_error("Duplicate diagnostic sample");
            switch(t.kind){
                case ObservableKind::volume:result[i]=state.v.at(t.index);break;
                case ObservableKind::pressure:result[i]=state.p.at(t.index);break;
                case ObservableKind::flow:result[i]=state.q.at(t.index);break;
                case ObservableKind::transport:result[i]=integral.at(t.index);break;
            }
            seen[i]=true;
        }
    });
    if(!detail::ok(result)||!detail::ok(integral)||
       std::find(seen.begin(),seen.end(),false)!=seen.end())
        throw std::runtime_error("Incomplete or nonfinite diagnostic prediction");
    for(std::size_t j=0;j<integral.size();++j)
        if(std::abs(integral[j]-orbit.cycle.net_ml[j])>2e-10*(1.+std::abs(integral[j])))
            throw std::runtime_error("Diagnostic transport ledger mismatch");
    return result;
}
inline double residuals(const Vector& values,const std::vector<ObjectiveTerm>& terms,Vector& r){
    if(values.size()!=terms.size())throw std::logic_error("Diagnostic prediction shape mismatch");
    r.resize(values.size());double loss=0.;
    for(std::size_t i=0;i<values.size();++i){
        r[i]=values[i]-terms[i].target;
        if(!detail::ok(r[i]))throw std::runtime_error("Nonfinite diagnostic residual");
        const double weighted=std::sqrt(terms[i].weight)*r[i];
        loss+=.5*weighted*weighted;
    }
    if(!detail::ok(loss))throw std::runtime_error("Nonfinite diagnostic loss");
    return loss;
}
} // namespace inverse_diagnostics_detail

// Report optimizer termination independently of numerical data rank.
// Even a converged regularized fit can be data-rank deficient.
// A diagnostic failure raises; it must not be silently represented as full
// rank. No covariance estimate or global uniqueness claim is made.
inline InverseDiagnostics fit_phase_inverse_diagnostics(
        const Network& base,double inventory,const Grid& grid,
        const std::vector<InverseVariable>& variables,const Objective& training,
        const std::vector<ObjectiveTerm>& holdout={},
        const InverseOptions& inverse_options={},const RankOptions& rank_options={}){
    using namespace inverse_diagnostics_detail;
    if(training.terms.empty()||training.terms.size()>64||holdout.size()>64)
        throw std::invalid_argument("Joint diagnostics allow 1-64 training and 0-64 holdout observations");
    for(const auto& t:training.terms)validate_term(base.config(),grid,t);
    for(const auto& t:holdout)validate_term(base.config(),grid,t);
    const PhaseInverseProblem problem(base,inventory,grid,variables,training);
    std::vector<SensitivityCoordinate> coordinates;
    std::vector<SensitivityObservation> observations;
    for(const auto& v:variables)coordinates.push_back({v.parameter,v.scale});
    for(const auto& t:training.terms)observations.push_back({t.phase,t.step,t.kind,t.index,t.weight});

    InverseDiagnostics out;
    out.initial_data=data_rank(Network(problem.config_at(problem.initial())),inventory,grid,
                               coordinates,observations,rank_options);
    out.fit=fit_phase_inverse(problem,inverse_options);
    const Network fitted(out.fit.evaluation.config);
    out.final_data=data_rank(fitted,inventory,grid,coordinates,observations,rank_options);
    const double training_loss=residuals(out.final_data.observations,training.terms,out.training_residuals);
    if(std::abs(training_loss-out.fit.evaluation.data_loss)>2e-9*(1.+std::abs(out.fit.evaluation.data_loss)))
        throw std::runtime_error("Rank predictions disagree with fitted data loss");
    out.holdout_predictions=primal_observations(fitted,inventory,grid,holdout);
    out.holdout_loss=residuals(out.holdout_predictions,holdout,out.holdout_residuals);
    return out;
}
} // namespace eon::cardio::phase
