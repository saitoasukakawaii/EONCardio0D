#pragma once
#include <eoncardio0d/experimental/phase_tangent.hpp>

namespace eon::cardio::phase {

// Each term references an exact sample (phase, local step), including either
// one-sided event limit. Integrals are signed cumulative branch transports,
// zero at cycle start, not periodic history. All weights are explicit.
enum class ObservableKind { volume, pressure, flow, transport };
enum class LossKind { linear, squared };
struct ObjectiveTerm {
    std::size_t phase;
    unsigned step;
    ObservableKind kind;
    std::size_t index;
    double target,weight;
    LossKind loss=LossKind::squared;
};
struct Objective { std::string name; std::vector<ObjectiveTerm> terms; };
struct ObjectiveGradient {
    std::string name;
    double value=0.;
    Vector gradient,periodic_multiplier;
    double adjoint_residual=0.;
};
struct AdjointResult {
    Periodic base;
    std::vector<ObjectiveGradient> objectives;
    std::size_t sample_count=0;
};

namespace adjoint_detail {
inline Matrix transpose(const Matrix& a){
    auto t=detail::zeros(a.front().size(),a.size());
    for(std::size_t i=0;i<a.size();++i)for(std::size_t j=0;j<a[i].size();++j)t[j][i]=a[i][j];
    return t;
}
inline double dot(const Vector& a,const Vector& b){
    if(a.size()!=b.size())throw std::logic_error("Adjoint dot shape");
    const double x=std::inner_product(a.begin(),a.end(),b.begin(),0.);
    if(!detail::ok(x))throw std::runtime_error("Nonfinite adjoint dot");
    return x;
}
inline void accumulate(Vector& a,const Vector& b,double scale=1.){
    if(a.size()!=b.size())throw std::logic_error("Adjoint accumulation shape");
    for(std::size_t i=0;i<a.size();++i)a[i]+=scale*b[i];
    if(!detail::ok(a))throw std::runtime_error("Nonfinite adjoint accumulation");
}
inline void validate_parameter(const Config& c,const Parameter& p){
    if(p.kind==ParameterKind::relative_resistance){
        if(p.index>=c.branches.size()||p.phase_index!=all_phases)throw std::invalid_argument("Invalid adjoint R parameter");
    }else if(p.kind==ParameterKind::relative_compliance||p.kind==ParameterKind::reference_volume_ml){
        if(p.index>=c.nodes.size()||(p.phase_index!=all_phases&&p.phase_index>=c.phases.size()))
            throw std::invalid_argument("Invalid adjoint storage parameter");
    }else throw std::invalid_argument("Invalid adjoint parameter kind");
}
struct Sample { std::size_t phase; unsigned step; double time; State state; Vector transport; };
struct Covector { Vector v,net; };
struct PhaseOperator { Matrix lhs_inverse_t,rhs_t; double h; };

inline double observation(const Sample& s,const ObjectiveTerm& t){
    switch(t.kind){
        case ObservableKind::volume:return s.state.v.at(t.index);
        case ObservableKind::pressure:return s.state.p.at(t.index);
        case ObservableKind::flow:return s.state.q.at(t.index);
        case ObservableKind::transport:return s.transport.at(t.index);
    }
    throw std::invalid_argument("Invalid objective observable kind");
}
// Q_V^T times a branch covector. Scheduled closed branches contribute zero.
inline Vector flow_transpose(const Config& c,std::size_t k,const Vector& w){
    Vector z(c.nodes.size());const auto& s=c.phases[k];
    for(std::size_t j=0;j<c.branches.size();++j){
        if(!s.open[j])continue;
        const auto& e=c.branches[j];const double a=w[j]/e.resistance;
        z[e.from]+=a/s.storage[e.from].compliance;
        z[e.to]-=a/s.storage[e.to].compliance;
    }
    if(!detail::ok(z))throw std::runtime_error("Nonfinite flow transpose");
    return z;
}
inline void add_observation(const Config& c,const Sample& s,const ObjectiveTerm& t,
                            double coefficient,Covector& l,Vector& direct,
                            const std::vector<Parameter>& params){
    if(t.kind==ObservableKind::volume){l.v[t.index]+=coefficient;return;}
    if(t.kind==ObservableKind::transport){l.net[t.index]+=coefficient;return;}
    const auto& ph=c.phases[s.phase];
    if(t.kind==ObservableKind::pressure)l.v[t.index]+=coefficient/ph.storage[t.index].compliance;
    else{
        Vector w(c.branches.size());w[t.index]=coefficient;
        accumulate(l.v,flow_transpose(c,s.phase,w));
    }
    for(std::size_t j=0;j<params.size();++j){
        const auto obs=tangent_detail::observe(c,s.phase,s.state,Vector(c.nodes.size()),Vector(c.branches.size()),params[j]);
        direct[j]+=coefficient*(t.kind==ObservableKind::pressure?obs.p[t.index]:obs.q[t.index]);
    }
}
} // namespace adjoint_detail

// One qualified primal orbit, followed by two reverse sweeps per objective.
// First compute the fixed-initial-volume covector; then solve the reduced
// periodic transpose problem. The second sweep uses the lifted terminal
// multiplier and accumulates all parameter contractions. No parameter-wise
// forward solve or periodic_tangent call. Fixed inventory, fixed time grid.
inline AdjointResult periodic_adjoint(const Network& network,double inventory_ml,const Grid& grid,
        const std::vector<Parameter>& params,const std::vector<Objective>& objectives){
    using namespace adjoint_detail;
    const auto& c=network.config();const auto n=c.nodes.size(),m=c.branches.size(),d=n-1;
    if(params.empty()||params.size()>64||objectives.empty()||objectives.size()>16||
       grid.steps.size()!=c.phases.size())throw std::invalid_argument("Invalid adjoint problem size");
    for(std::size_t j=0;j<params.size();++j){
        validate_parameter(c,params[j]);
        for(std::size_t i=0;i<j;++i)
            if(params[i].kind==params[j].kind&&params[i].index==params[j].index&&params[i].phase_index==params[j].phase_index)
                throw std::invalid_argument("Duplicate adjoint parameter");
    }
    std::vector<std::size_t> offset(c.phases.size());
    std::size_t sample_count=0,terms=0;
    for(std::size_t k=0;k<grid.steps.size();++k){
        if(grid.steps[k]==0||grid.steps[k]>20000)throw std::invalid_argument("Invalid adjoint phase grid");
        offset[k]=sample_count;sample_count+=static_cast<std::size_t>(grid.steps[k])+1;
    }
    if(sample_count>20000||sample_count*(2*n+2*m)>2000000||
       sample_count*params.size()*objectives.size()*(n+m)>50000000)
        throw std::invalid_argument("Adjoint work budget exceeded");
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
    const double th=detail::theta(grid.scheme);
    std::vector<PhaseOperator> ops;
    for(std::size_t k=0;k<c.phases.size();++k){
        const double h=c.phases[k].duration_s/static_cast<double>(grid.steps[k]);
        const auto a=tangent_detail::jacobian(c,k),I=detail::eye(n);
        ops.push_back({transpose(detail::solve(detail::add(I,a,-th*h),I)),
                       transpose(detail::add(I,a,(1.-th)*h)),h});
    }
    std::vector<Sample> samples;samples.reserve(sample_count);
    AdjointResult out;Vector net(m);
    out.base=network.periodic(inventory_ml,grid,[&](std::size_t k,double t,const State& x){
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
    if(samples.size()!=sample_count||samples.back().step!=grid.steps.back())
        throw std::runtime_error("Incomplete adjoint trajectory");
    for(std::size_t j=0;j<m;++j)
        if(std::abs(net[j]-out.base.cycle.net_ml[j])>2e-10*(1.+std::abs(net[j])))
            throw std::runtime_error("Primal adjoint transport mismatch");
    out.sample_count=samples.size();
    auto fixed_transpose=detail::eye(d);
    for(std::size_t i=0;i<d;++i)for(std::size_t j=0;j<d;++j)
        fixed_transpose[i][j]-=out.base.reduced_monodromy[j][i];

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
        out.objectives.push_back(std::move(result));
    }
    return out;
}
} // namespace eon::cardio::phase
