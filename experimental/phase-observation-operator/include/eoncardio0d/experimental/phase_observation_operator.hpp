#pragma once
#include <eoncardio0d/experimental/phase_identifiability.hpp>
#include <eoncardio0d/experimental/phase_cached_adjoint.hpp>
#include <cmath>
#include <optional>
#include <stdexcept>
#include <utility>

namespace eon::cardio::phase {

// Matrix-free in observation/parameter space: no full observation
// Jacobian, no parameter-wise forward solves, and no normal matrix.
// The small state-space theta operators are explicit.
class PhaseObservationOperator {
    struct PhaseStep {
        Matrix inverse_lhs,advance;
        double h;
    };
    struct Direction {
        Vector log_resistance;
        Matrix log_compliance,reference_volume;
    };
    Network network_;
    double inventory_;
    Grid grid_;
    std::vector<SensitivityCoordinate> coordinates_;
    std::vector<SensitivityObservation> observations_;
    std::vector<Parameter> parameters_;
    std::vector<PhaseStep> steps_;
    std::optional<CachedPeriodicAdjoint> cache_;
    std::vector<std::vector<std::size_t>> observation_rows_;
    Vector values_,sqrt_weights_;

    Direction coefficients(const Vector& d) const {
        if(d.size()!=coordinates_.size()||!detail::ok(d))
            throw std::invalid_argument("Invalid observation direction");
        const auto& c=network_.config();
        Direction out{Vector(c.branches.size()),detail::zeros(c.phases.size(),c.nodes.size()),
                      detail::zeros(c.phases.size(),c.nodes.size())};
        for(std::size_t j=0;j<d.size();++j){
            const auto& coordinate=coordinates_[j];
            const auto& p=coordinate.parameter;
            const double v=coordinate.scale*d[j];
            if(!detail::ok(v))throw std::invalid_argument("Nonfinite physical direction");
            if(p.kind==ParameterKind::relative_resistance){
                out.log_resistance[p.index]=v;
            }else{
                auto& a=p.kind==ParameterKind::relative_compliance?
                    out.log_compliance:out.reference_volume;
                for(std::size_t k=0;k<c.phases.size();++k)
                    if(p.phase_index==all_phases||p.phase_index==k)a[k][p.index]=v;
            }
        }
        return out;
    }

    ObservableTangent observe_direction(const adjoint_detail::Sample& sample,
            const Vector& dv,const Vector& transport,const Direction& d) const {
        const auto& c=network_.config();
        const auto& ph=c.phases[sample.phase];
        ObservableTangent out{dv,Vector(dv.size()),Vector(c.branches.size()),transport};
        for(std::size_t i=0;i<dv.size();++i){
            const auto& storage=ph.storage[i];
            out.p[i]=dv[i]/storage.compliance
                     -sample.state.p[i]*d.log_compliance[sample.phase][i]
                     -d.reference_volume[sample.phase][i]/storage.compliance;
        }
        for(std::size_t j=0;j<c.branches.size();++j){
            if(!ph.open[j])continue;
            const auto& b=c.branches[j];
            out.q[j]=(out.p[b.from]-out.p[b.to])/b.resistance
                     -sample.state.q[j]*d.log_resistance[j];
        }
        if(!detail::ok(out.v)||!detail::ok(out.p)||!detail::ok(out.q)||!detail::ok(out.net_ml))
            throw std::runtime_error("Nonfinite observation tangent");
        return out;
    }

    static double tangent_observation(const ObservableTangent& t,const SensitivityObservation& o){
        switch(o.kind){
            case ObservableKind::volume:return t.v.at(o.index);
            case ObservableKind::pressure:return t.p.at(o.index);
            case ObservableKind::flow:return t.q.at(o.index);
            case ObservableKind::transport:return t.net_ml.at(o.index);
        }
        throw std::invalid_argument("Invalid directional observable");
    }

public:
    PhaseObservationOperator(Network network,double inventory,Grid grid,
            std::vector<SensitivityCoordinate> coordinates,
            std::vector<SensitivityObservation> observations)
        :network_(std::move(network)),inventory_(inventory),grid_(std::move(grid)),
         coordinates_(std::move(coordinates)),observations_(std::move(observations)){
        const auto& c=network_.config();
        const auto n=c.nodes.size(),m=c.branches.size();
        if(coordinates_.empty()||coordinates_.size()>64||observations_.empty()||
           observations_.size()>4096||grid_.steps.size()!=c.phases.size()||
           !detail::ok(inventory_)||inventory_<=0.)
            throw std::invalid_argument("Invalid observation operator dimensions or inventory");
        for(std::size_t j=0;j<coordinates_.size();++j){
            const auto& x=coordinates_[j];
            adjoint_detail::validate_parameter(c,x.parameter);
            if(!detail::ok(x.scale)||x.scale<=0.)throw std::invalid_argument("Invalid coordinate scale");
            for(std::size_t i=0;i<j;++i)
                if(identifiability_detail::overlap(x.parameter,coordinates_[i].parameter))
                    throw std::invalid_argument("Overlapping observation coordinates");
            parameters_.push_back(x.parameter);
        }
        std::vector<std::size_t> offsets(c.phases.size());
        std::size_t count=0;
        for(std::size_t k=0;k<grid_.steps.size();++k){
            if(grid_.steps[k]==0||grid_.steps[k]>20000)
                throw std::invalid_argument("Invalid observation grid");
            offsets[k]=count;count+=static_cast<std::size_t>(grid_.steps[k])+1;
        }
        if(count>20000||count*(2*n+2*m)>2000000||
           count*parameters_.size()*(n+m)>50000000||
           observations_.size()*parameters_.size()*(n+m)>50000000)
            throw std::invalid_argument("Observation operator work budget exceeded");
        observation_rows_.resize(count);
        for(std::size_t i=0;i<observations_.size();++i){
            const auto& o=observations_[i];
            const bool storage=o.kind==ObservableKind::volume||o.kind==ObservableKind::pressure;
            const bool branch=o.kind==ObservableKind::flow||o.kind==ObservableKind::transport;
            if(o.phase>=c.phases.size()||o.step>grid_.steps[o.phase]||!(storage||branch)||
               o.index>=(storage?n:m)||!detail::ok(o.weight)||o.weight<0.)
                throw std::invalid_argument("Invalid operator observation");
            sqrt_weights_.push_back(std::sqrt(o.weight));
            observation_rows_[offsets[o.phase]+o.step].push_back(i);
        }
        // Both actions share the same qualified orbit and per-phase
        // inverse theta factor. No second primal solve at construction.
        cache_.emplace(network_,inventory_,grid_);
        for(const auto& reverse:cache_->phase_operators()){
            auto inverse=adjoint_detail::transpose(reverse.lhs_inverse_t);
            auto rhs=adjoint_detail::transpose(reverse.rhs_t);
            auto advance=detail::mul(inverse,rhs);
            steps_.push_back({std::move(inverse),std::move(advance),reverse.h});
        }
        const auto& samples=cache_->samples();
        if(samples.size()!=count)throw std::logic_error("Cache/operator sample count mismatch");
        values_.resize(observations_.size());
        for(std::size_t i=0;i<observations_.size();++i){
            const auto& o=observations_[i];
            const ObjectiveTerm term{o.phase,o.step,o.kind,o.index,0.,1.,LossKind::linear};
            values_[i]=adjoint_detail::observation(samples.at(offsets[o.phase]+o.step),term);
        }
        if(!detail::ok(values_))throw std::runtime_error("Nonfinite operator predictions");
    }
    const Vector& values() const noexcept{return values_;}
    const CachedPeriodicAdjoint& cached_adjoint() const noexcept{return *cache_;}
    std::size_t observation_count() const noexcept{return observations_.size();}
    std::size_t parameter_count() const noexcept{return coordinates_.size();}

    // Two directional sweeps share the cached primal trajectory. First
    // propagate with zero initial tangent to obtain the period-map forcing.
    // Solve the fixed-inventory reduced closure, then recover all J d rows.
    Vector apply(const Vector& direction) const {
        const auto& c=network_.config();
        const auto& samples=cache_->samples();
        const auto& base=cache_->base();
        const auto n=c.nodes.size(),m=c.branches.size(),reduced=n-1;
        const double th=detail::theta(grid_.scheme);
        const auto d=coefficients(direction);
        const Vector zero_v(n),zero_q(m);
        std::vector<Vector> forcing;
        forcing.reserve(samples.size());
        for(const auto& sample:samples)
            forcing.push_back(tangent_detail::incidence(c,observe_direction(sample,zero_v,zero_q,d).q));
        const auto advance=[&](const Vector& old,std::size_t i){
            const auto& step=steps_[samples[i].phase];
            Vector rhs(n);
            for(std::size_t j=0;j<n;++j)
                rhs[j]=step.h*((1.-th)*forcing[i-1][j]+th*forcing[i][j]);
            auto next=detail::apply(step.advance,old);
            adjoint_detail::accumulate(next,detail::apply(step.inverse_lhs,rhs));
            return next;
        };
        Vector source(n);
        for(std::size_t i=1;i<samples.size();++i)
            if(samples[i].phase==samples[i-1].phase)source=advance(source,i);
        auto a=detail::eye(reduced),rhs=detail::zeros(reduced,1);
        for(std::size_t i=0;i<reduced;++i){
            rhs[i][0]=source[i];
            for(std::size_t j=0;j<reduced;++j)a[i][j]-=base.reduced_monodromy[i][j];
        }
        const auto independent=detail::solve(a,rhs);
        Vector seed(n);
        for(std::size_t i=0;i<reduced;++i){seed[i]=independent[i][0];seed.back()-=seed[i];}
        Vector dv=seed,net(m),out(observations_.size());
        auto old=observe_direction(samples.front(),dv,net,d);
        for(std::size_t i=0;i<samples.size();++i){
            if(i>0&&samples[i].phase==samples[i-1].phase){
                const double h=steps_[samples[i].phase].h;
                auto next=advance(dv,i);
                auto current=observe_direction(samples[i],next,net,d);
                Vector dn(m);
                for(std::size_t j=0;j<m;++j){
                    dn[j]=h*((1.-th)*old.q[j]+th*current.q[j]);
                    net[j]+=dn[j];
                }
                const auto balance=tangent_detail::incidence(c,dn);
                for(std::size_t j=0;j<n;++j){
                    const double defect=std::abs(next[j]-dv[j]-balance[j]);
                    if(!detail::ok(defect)||defect>2e-10*(1.+std::abs(next[j])+std::abs(dv[j])+std::abs(balance[j])))
                        throw std::runtime_error("Operator directional step ledger mismatch");
                }
                dv=std::move(next);
                current.net_ml=net;old=std::move(current);
            }else{
                // Scheduled switches preserve both volume and accumulated
                // transport but may change instantaneous pressure/flow.
                old=observe_direction(samples[i],dv,net,d);
            }
            const double err=std::abs(detail::sum(dv));
            if(!detail::ok(err)||err>2e-8*(1.+detail::maxabs(dv))||!detail::ok(net))
                throw std::runtime_error("Operator directional inventory mismatch");
            for(const auto row:observation_rows_[i])
                out[row]=sqrt_weights_[row]*tangent_observation(old,observations_[row]);
        }
        const auto cycle_balance=tangent_detail::incidence(c,net);
        for(std::size_t j=0;j<n;++j){
            const double limit=2e-8*(1.+std::abs(seed[j])+std::abs(dv[j]));
            if(std::abs(dv[j]-seed[j])>limit||
               !detail::ok(cycle_balance[j])||std::abs(dv[j]-seed[j]-cycle_balance[j])>limit)
                throw std::runtime_error("Operator directional cycle closure mismatch");
        }
        if(!detail::ok(out))throw std::runtime_error("Nonfinite weighted directional observations");
        return out;
    }

    // One aggregate linear observation objective gives J^T w. Reuse the
    // same qualified trajectory and reverse operators as the tangent;
    // objective-dependent covectors are reconstructed on each call.
    Vector apply_transpose(const Vector& w) const{
        if(w.size()!=observations_.size()||!detail::ok(w))
            throw std::invalid_argument("Invalid observation covector");
        Objective objective{"observation_transpose",{}};
        objective.terms.reserve(w.size());
        for(std::size_t i=0;i<w.size();++i){
            const auto& o=observations_[i];
            const double coefficient=sqrt_weights_[i]*w[i];
            if(!detail::ok(coefficient))throw std::invalid_argument("Nonfinite observation covector weight");
            objective.terms.push_back({o.phase,o.step,o.kind,o.index,0.,coefficient,LossKind::linear});
        }
        auto result=cache_->evaluate(parameters_,{objective});
        auto out=std::move(result.at(0).gradient);
        for(std::size_t j=0;j<out.size();++j)out[j]*=coordinates_[j].scale;
        if(!detail::ok(out))throw std::runtime_error("Nonfinite observation transpose");
        return out;
    }

    Vector gauss_newton(const Vector& direction,const Vector& penalty) const{
        if(penalty.size()!=coordinates_.size()||!detail::ok(penalty)||
           std::any_of(penalty.begin(),penalty.end(),[](double p){return p<0.;}))
            throw std::invalid_argument("Invalid observation curvature penalty");
        auto out=apply_transpose(apply(direction));
        for(std::size_t j=0;j<out.size();++j)out[j]+=penalty[j]*direction[j];
        if(!detail::ok(out))throw std::runtime_error("Nonfinite observation curvature action");
        return out;
    }
};
} // namespace eon::cardio::phase
