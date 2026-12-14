#pragma once
#include <eoncardio0d/experimental/phase_adjoint.hpp>
#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace eon::cardio::phase {

// Dimensionless coordinate z: R/C = base * exp(scale*z), Vref = base + scale*z.
// Bounds, initial point and prior are in z coordinates; scale is explicit.
struct InverseVariable {
    Parameter parameter;
    double scale,lower,upper,initial,prior,penalty;
};
struct InverseEvaluation {
    Config config;
    double data_loss=0.,regularization_loss=0.;
    Vector gradient;
    double objective() const {return data_loss+regularization_loss;}
};

class PhaseInverseProblem {
    Network base_;
    double inventory_;
    Grid grid_;
    std::vector<InverseVariable> variables_;
    Objective data_;

    static bool overlaps(const Parameter& a,const Parameter& b) {
        return a.kind==b.kind&&a.index==b.index&&
            (a.phase_index==b.phase_index||a.phase_index==all_phases||b.phase_index==all_phases);
    }
public:
    PhaseInverseProblem(Network base,double inventory,Grid grid,
                        std::vector<InverseVariable> variables,Objective data)
        :base_(std::move(base)),inventory_(inventory),grid_(std::move(grid)),
         variables_(std::move(variables)),data_(std::move(data)) {
        if(variables_.empty()||variables_.size()>64||!detail::ok(inventory_)||inventory_<=0.)
            throw std::invalid_argument("Invalid inverse dimensions or inventory");
        bool weighted=false;
        for(const auto& t:data_.terms) {
            if(t.loss!=LossKind::squared||!detail::ok(t.weight)||t.weight<0.)
                throw std::invalid_argument("Inverse requires nonnegative squared observation losses");
            weighted=weighted||t.weight>0.;
        }
        if(!weighted)throw std::invalid_argument("Inverse requires positive observation weight");
        Vector lo,hi;
        for(std::size_t j=0;j<variables_.size();++j) {
            const auto& v=variables_[j];
            adjoint_detail::validate_parameter(base_.config(),v.parameter);
            if(!detail::ok(v.scale)||v.scale<=0.||!detail::ok(v.lower)||!detail::ok(v.upper)||
               !detail::ok(v.initial)||!detail::ok(v.prior)||!detail::ok(v.penalty)||v.penalty<0.||
               !(v.lower<v.upper)||v.initial<v.lower||v.initial>v.upper)
                throw std::invalid_argument("Invalid inverse scale, bounds, initial point or prior");
            for(std::size_t i=0;i<j;++i)
                if(overlaps(v.parameter,variables_[i].parameter))
                    throw std::invalid_argument("Overlapping inverse parameter coordinates");
            lo.push_back(v.lower);hi.push_back(v.upper);
        }
        // Independent monotone coordinates: validate transformed parameter
        // endpoints, not periodic feasibility (which is trial-dependent).
        (void)Network(config_at(lo));(void)Network(config_at(hi));
    }
    const std::vector<InverseVariable>& variables() const noexcept {return variables_;}
    Vector initial() const {
        Vector z;z.reserve(variables_.size());
        for(const auto& v:variables_)z.push_back(v.initial);
        return z;
    }
    Config config_at(const Vector& z) const {
        if(z.size()!=variables_.size()||!detail::ok(z))
            throw std::invalid_argument("Invalid inverse coordinate vector");
        auto c=base_.config();
        for(std::size_t j=0;j<z.size();++j) {
            const auto& v=variables_[j];const auto& p=v.parameter;
            if(z[j]<v.lower||z[j]>v.upper)throw std::invalid_argument("Inverse coordinate outside bounds");
            const double q=v.scale*z[j];
            if(!detail::ok(q))throw std::invalid_argument("Nonfinite inverse parameter transform");
            if(p.kind==ParameterKind::relative_resistance)c.branches[p.index].resistance*=std::exp(q);
            else for(std::size_t k=0;k<c.phases.size();++k) {
                if(p.phase_index!=all_phases&&p.phase_index!=k)continue;
                auto& s=c.phases[k].storage[p.index];
                if(p.kind==ParameterKind::relative_compliance)s.compliance*=std::exp(q);
                else s.reference_volume+=q;
            }
        }
        return c;
    }
    InverseEvaluation evaluate(const Vector& z) const {
        Network candidate(config_at(z));
        std::vector<Parameter> params;params.reserve(variables_.size());
        for(const auto& v:variables_)params.push_back(v.parameter);
        // One primal orbit and one aggregate objective's two reverse sweeps.
        // Local relative R/C derivatives become log-coordinate derivatives.
        const auto adj=periodic_adjoint(candidate,inventory_,grid_,params,{data_});
        const auto& result=adj.objectives.at(0);
        InverseEvaluation e;
        e.config=candidate.config();e.data_loss=result.value;e.gradient=result.gradient;
        for(std::size_t j=0;j<z.size();++j) {
            const auto& v=variables_[j];
            e.gradient[j]*=v.scale;
            if(v.penalty>0.) {
                const double delta=z[j]-v.prior;
                e.regularization_loss+=.5*v.penalty*delta*delta;
                e.gradient[j]+=v.penalty*delta;
            }
        }
        if(!detail::ok(e.objective())||!detail::ok(e.gradient))
            throw std::runtime_error("Nonfinite inverse objective or gradient");
        return e;
    }
};

enum class InverseStatus { converged,iteration_limit,evaluation_limit,line_search_failed };
struct InverseOptions {
    double gradient_tolerance=1e-8;
    unsigned max_iterations=300,max_evaluations=1600,max_backtracks=32;
};
struct InverseResult {
    Vector coordinates;
    InverseEvaluation evaluation;
    InverseStatus status=InverseStatus::iteration_limit;
    double projected_gradient_inf=0.;
    unsigned iterations=0,evaluations=0,invalid_trials=0;
    std::string last_invalid_trial;
    Vector objective_history;
};

namespace inverse_detail {
inline Vector projected(const Vector& z,const Vector& gradient,double step,
                        const std::vector<InverseVariable>& variables) {
    Vector y=z;
    for(std::size_t j=0;j<y.size();++j)
        y[j]=std::clamp(z[j]-step*gradient[j],variables[j].lower,variables[j].upper);
    return y;
}
inline Vector difference(const Vector& a,const Vector& b) {
    Vector d=a;
    for(std::size_t j=0;j<d.size();++j)d[j]-=b[j];
    if(!detail::ok(d))throw std::runtime_error("Nonfinite inverse coordinate difference");
    return d;
}
} // namespace inverse_detail

// Spectral projected gradient with monotone Armijo backtracking. Stop on the
// box KKT projected-gradient mapping, never on small objective change alone.
// Invalid trial orbits are rejected and counted, not interpreted as success.
inline InverseResult fit_phase_inverse(const PhaseInverseProblem& problem,
                                       const InverseOptions& options={}) {
    using namespace inverse_detail;
    if(!detail::ok(options.gradient_tolerance)||options.gradient_tolerance<=0.||
       options.max_iterations==0||options.max_iterations>1000||
       options.max_evaluations==0||options.max_evaluations>4096||
       options.max_backtracks==0||options.max_backtracks>64)
        throw std::invalid_argument("Invalid inverse options");
    const auto& variables=problem.variables();
    InverseResult out;
    out.coordinates=problem.initial();
    out.evaluation=problem.evaluate(out.coordinates);
    out.evaluations=1;out.objective_history.push_back(out.evaluation.objective());
    double spectral_step=1.;
    constexpr double min_step=1e-8,max_step=1e4,armijo=1e-4;
    for(;;) {
        const auto& z=out.coordinates;const auto& g=out.evaluation.gradient;
        out.projected_gradient_inf=detail::maxabs(difference(z,projected(z,g,1.,variables)));
        if(out.projected_gradient_inf<=options.gradient_tolerance) {
            out.status=InverseStatus::converged;return out;
        }
        if(out.iterations>=options.max_iterations) {
            out.status=InverseStatus::iteration_limit;return out;
        }
        if(out.evaluations>=options.max_evaluations) {
            out.status=InverseStatus::evaluation_limit;return out;
        }
        double step=spectral_step;
        bool accepted=false;
        for(unsigned k=0;k<options.max_backtracks;++k,step*=.5) {
            if(out.evaluations>=options.max_evaluations) {
                out.status=InverseStatus::evaluation_limit;return out;
            }
            auto trial=projected(z,g,step,variables);
            const auto displacement=difference(trial,z);
            const double slope=adjoint_detail::dot(g,displacement);
            if(!(slope<0.))continue;
            InverseEvaluation next;
            ++out.evaluations;
            try {
                next=problem.evaluate(trial);
            }catch(const std::invalid_argument& error) {
                ++out.invalid_trials;out.last_invalid_trial=error.what();continue;
            }catch(const std::runtime_error& error) {
                ++out.invalid_trials;out.last_invalid_trial=error.what();continue;
            }
            const double old=out.evaluation.objective();
            if(!(next.objective()<old&&next.objective()<=old+armijo*slope))continue;
            const auto dg=difference(next.gradient,g);
            const double sy=adjoint_detail::dot(displacement,dg);
            const double ss=adjoint_detail::dot(displacement,displacement);
            spectral_step=sy>0.?std::clamp(ss/sy,min_step,max_step):1.;
            out.coordinates=std::move(trial);out.evaluation=std::move(next);
            ++out.iterations;out.objective_history.push_back(out.evaluation.objective());
            accepted=true;break;
        }
        if(!accepted) {
            out.status=out.evaluations>=options.max_evaluations?InverseStatus::evaluation_limit:
                InverseStatus::line_search_failed;
            return out;
        }
    }
}
} // namespace eon::cardio::phase
