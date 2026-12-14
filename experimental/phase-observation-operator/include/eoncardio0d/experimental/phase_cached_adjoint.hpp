#pragma once
#include <eoncardio0d/experimental/phase_adjoint.hpp>
#include <utility>

namespace eon::cardio::phase {

// Owns a qualified periodic trajectory and its small-state reverse operators.
// All objective-dependent covectors and gradient accumulators remain local.
// Construct a new cache whenever any model, inventory or grid value changes.
// No mutable or caller-supplied trajectory is accepted by this API.
class CachedPeriodicAdjoint {
    Network network_;
    Grid grid_;
    std::vector<std::size_t> offset_;
    std::vector<adjoint_detail::PhaseOperator> operators_;
    std::vector<adjoint_detail::Sample> samples_;
    Periodic base_;
    Matrix fixed_transpose_;
public:
    CachedPeriodicAdjoint(Network network,double inventory_ml,Grid input_grid)
        :network_(std::move(network)),grid_(std::move(input_grid)){
        using namespace adjoint_detail;
        const auto& c=network_.config();
        const auto& network_ref=network_;
        const auto& grid=grid_;
        const auto n=c.nodes.size(),m=c.branches.size(),d=n-1;
        if(grid.steps.size()!=c.phases.size()||!detail::ok(inventory_ml)||inventory_ml<=0.)
            throw std::invalid_argument("Invalid cached adjoint inventory or grid");
        offset_.resize(c.phases.size());
        std::size_t sample_count=0;
        for(std::size_t k=0;k<grid.steps.size();++k){
            if(grid.steps[k]==0||grid.steps[k]>20000)
                throw std::invalid_argument("Invalid cached adjoint phase grid");
            offset_[k]=sample_count;
            sample_count+=static_cast<std::size_t>(grid.steps[k])+1;
        }
        if(sample_count>20000||sample_count*(2*n+2*m)>2000000)
            throw std::invalid_argument("Cached adjoint trajectory budget exceeded");
        const double th=detail::theta(grid.scheme);
        auto& ops=operators_;
        auto& samples=samples_;
        for(std::size_t k=0;k<c.phases.size();++k){
            const double h=c.phases[k].duration_s/static_cast<double>(grid.steps[k]);
            const auto a=tangent_detail::jacobian(c,k),I=detail::eye(n);
            ops.push_back({transpose(detail::solve(detail::add(I,a,-th*h),I)),
                           transpose(detail::add(I,a,(1.-th)*h)),h});
        }
        samples.reserve(sample_count);
        Vector net(m);
        base_=network_ref.periodic(inventory_ml,grid,[&](std::size_t k,double t,const State& x){
            unsigned step=0;
            if(!samples.empty()){
                const auto& old=samples.back();
                if(k==old.phase){
                    step=old.step+1;
                    const double h=ops[k].h;
                    if(step>grid.steps[k]||!(t>old.time)||std::abs(t-old.time-h)>2e-12*(1.+std::abs(t)))
                        throw std::runtime_error("Unexpected adjoint sample time");
                    for(std::size_t j=0;j<m;++j)net[j]+=h*((1.-th)*old.state.q[j]+th*x.q[j]);
                }else if(k!=old.phase+1||old.step!=grid.steps[old.phase]||t!=old.time||x.v!=old.state.v)
                    throw std::runtime_error("Unexpected adjoint phase reset");
            }else if(k!=0||t!=0.)throw std::runtime_error("Unexpected adjoint origin");
            if(!detail::ok(net))throw std::runtime_error("Nonfinite adjoint transport");
            samples.push_back({k,step,t,x,net});
        });
        if(samples.size()!=sample_count||samples.back().phase+1!=c.phases.size()||samples.back().step!=grid.steps.back())
            throw std::runtime_error("Incomplete adjoint trajectory");
        for(std::size_t j=0;j<m;++j)
            if(std::abs(net[j]-base_.cycle.net_ml[j])>2e-10*(1.+std::abs(net[j])))
                throw std::runtime_error("Primal adjoint transport mismatch");

        fixed_transpose_=detail::eye(d);
        for(std::size_t i=0;i<d;++i)for(std::size_t j=0;j<d;++j)
            fixed_transpose_[i][j]-=base_.reduced_monodromy[j][i];
    }

    const Network& network() const noexcept{return network_;}
    const Grid& grid() const noexcept{return grid_;}
    const Periodic& base() const noexcept{return base_;}
    const std::vector<adjoint_detail::Sample>& samples() const noexcept{return samples_;}
    const std::vector<adjoint_detail::PhaseOperator>& phase_operators() const noexcept{return operators_;}

    // This method cannot invoke Network::periodic. A varying objective or
    // covector needs only two reverse sweeps and a reduced transpose solve.
    // Reusing the trajectory never reuses objective-specific adjoint state.
    std::vector<ObjectiveGradient> evaluate(const std::vector<Parameter>& params,
                                            const std::vector<Objective>& objectives) const{
        using namespace adjoint_detail;
        const auto& c=network_.config();
        const auto& grid=grid_;
        const auto& offset=offset_;
        const auto& ops=operators_;
        const auto& samples=samples_;
        const auto& fixed_transpose=fixed_transpose_;
        const auto n=c.nodes.size(),m=c.branches.size(),d=n-1;
        const auto sample_count=samples.size();
        if(params.empty()||params.size()>64||objectives.empty()||objectives.size()>16)
            throw std::invalid_argument("Invalid cached adjoint problem size");
        if(sample_count*params.size()*objectives.size()*(n+m)>50000000)
            throw std::invalid_argument("Cached adjoint work budget exceeded");
        for(std::size_t j=0;j<params.size();++j){
            validate_parameter(c,params[j]);
            for(std::size_t i=0;i<j;++i)
                if(params[i].kind==params[j].kind&&params[i].index==params[j].index&&params[i].phase_index==params[j].phase_index)
                    throw std::invalid_argument("Duplicate adjoint parameter");
        }

        std::size_t terms=0;
        std::set<std::string> names;
        for(const auto& objective:objectives){
            if(objective.name.empty()||!names.insert(objective.name).second||objective.terms.empty()||
               objective.terms.size()>4096)throw std::invalid_argument("Invalid adjoint objective");
            terms+=objective.terms.size();
            for(const auto& t:objective.terms){
                const bool storage=t.kind==ObservableKind::volume||t.kind==ObservableKind::pressure;
                const bool branch=t.kind==ObservableKind::flow||t.kind==ObservableKind::transport;
                if(t.phase>=grid.steps.size()||t.step>grid.steps[t.phase]||
                   !(storage||branch)||t.index>=(storage?n:m)||!detail::ok(t.target)||!detail::ok(t.weight)||
                   (t.loss!=LossKind::linear&&t.loss!=LossKind::squared)||
                   (t.loss==LossKind::squared&&t.weight<0.))
                    throw std::invalid_argument("Invalid objective term");
            }
        }
        if(terms>8192)throw std::invalid_argument("Objective term budget exceeded");

        if(terms*params.size()*(n+m)>50000000)
            throw std::invalid_argument("Cached adjoint observation work budget exceeded");
        const double th=detail::theta(grid.scheme);
        std::vector<ObjectiveGradient> out;
        out.reserve(objectives.size());
        for(const auto& objective:objectives){
            ObjectiveGradient result;result.name=objective.name;result.gradient=Vector(params.size());
            std::vector<Covector> local(sample_count,{Vector(n),Vector(m)});
            for(const auto& t:objective.terms){
                const auto i=offset[t.phase]+t.step;const auto& s=samples[i];
                if(s.phase!=t.phase||s.step!=t.step)throw std::logic_error("Objective sample mismatch");
                const double residual=observation(s,t)-t.target;
                const double w=t.loss==LossKind::squared?t.weight*residual:t.weight;
                result.value+=t.loss==LossKind::squared?.5*w*residual:w*residual;
                add_observation(c,s,t,w,local[i],result.gradient,params);
            }
            if(!detail::ok(result.value)||!detail::ok(result.gradient))throw std::runtime_error("Nonfinite objective");
            const auto reverse=[&](const Vector& terminal,Vector* gradient){
                Covector l{terminal,Vector(m)};
                for(std::size_t i=samples.size();i-->0;){
                    accumulate(l.v,local[i].v);accumulate(l.net,local[i].net);
                    if(i==0)break;
                    const auto& now=samples[i];const auto& old=samples[i-1];
                    // Zero-time reset: both volume and cumulative transport
                    // have identity Jacobian. The observation law changes.
                    if(now.phase!=old.phase)continue;
                    const auto k=now.phase;const auto& op=ops[k];
                    const auto qv=flow_transpose(c,k,l.net);
                    auto rhs=l.v;accumulate(rhs,qv,th*op.h);
                    const auto a=detail::apply(op.lhs_inverse_t,rhs);
                    if(gradient){
                        for(std::size_t j=0;j<params.size();++j){
                            const auto p0=tangent_detail::observe(c,k,old.state,Vector(n),Vector(m),params[j]);
                            const auto p1=tangent_detail::observe(c,k,now.state,Vector(n),Vector(m),params[j]);
                            Vector dq(m);
                            for(std::size_t e=0;e<m;++e)dq[e]=op.h*((1.-th)*p0.q[e]+th*p1.q[e]);
                            (*gradient)[j]+=dot(a,tangent_detail::incidence(c,dq))+dot(l.net,dq);
                        }
                        if(!detail::ok(*gradient))throw std::runtime_error("Nonfinite adjoint gradient");
                    }
                    l.v=detail::apply(op.rhs_t,a);accumulate(l.v,qv,(1.-th)*op.h);
                }
                return l.v;
            };
            const auto partial=reverse(Vector(n),nullptr);
            auto rhs=detail::zeros(d,1);
            // Independent chart B=[I;-1^T], fixed total blood volume.
            for(std::size_t i=0;i<d;++i)rhs[i][0]=partial[i]-partial.back();
            const auto mu=detail::solve(fixed_transpose,rhs);
            Vector lifted(n);result.periodic_multiplier=Vector(d);
            for(std::size_t i=0;i<d;++i)lifted[i]=result.periodic_multiplier[i]=mu[i][0];
            const auto origin=reverse(lifted,&result.gradient);
            for(std::size_t i=0;i<d;++i)
                result.adjoint_residual=std::max(result.adjoint_residual,std::abs(origin[i]-origin.back()-lifted[i]));
            if(!detail::ok(result.adjoint_residual)||
               result.adjoint_residual>2e-8*(1.+detail::maxabs(origin)+detail::maxabs(lifted)))
                throw std::runtime_error("Reduced periodic adjoint did not close");
            out.push_back(std::move(result));
        }

        return out;
    }
};
} // namespace eon::cardio::phase
