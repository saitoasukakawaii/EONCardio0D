#pragma once
#include <eoncardio0d/experimental/saltation.hpp>

namespace eon::cardio::experimental {

// Fixed-phase differential coordinates; each stage is a local derivative
// evaluated on one accepted, matched trajectory. A guard is never inferred
// from a matrix. Event covectors refer to the incoming fixed-time state.
struct HybridDerivativeStage {
    Matrix state, parameter;
    Vector event_state, event_parameter;
};
inline HybridDerivativeStage event_stage(const SaltationMap& z) {
    return {z.state,z.parameter,z.event_state,z.event_parameter};
}
struct HybridChainResult {
    Matrix state,parameter,event_initial,event_parameter;
};
struct HybridAdjointResult {
    Vector initial,parameter;
};

namespace chain_detail {
struct Shape {std::size_t n,m,events;};
inline Shape validate(const std::vector<HybridDerivativeStage>& stages) {
    if(stages.empty()||stages.front().state.empty()||stages.front().parameter.empty())
        throw std::invalid_argument("Empty hybrid derivative chain");
    Shape s{stages.front().state.size(),stages.front().parameter.front().size(),0};
    for(const auto& z:stages){
        const bool event=!z.event_state.empty();
        if(z.state.size()!=s.n||z.parameter.size()!=s.n||
           (event&&(z.event_state.size()!=s.n||z.event_parameter.size()!=s.m))||
           (!event&&!z.event_parameter.empty())||
           !implicit_detail::finite(z.event_state)||!implicit_detail::finite(z.event_parameter))
            throw std::invalid_argument("Invalid hybrid stage shape");
        for(std::size_t i=0;i<s.n;++i)
            if(z.state[i].size()!=s.n||z.parameter[i].size()!=s.m||
               !implicit_detail::finite(z.state[i])||!implicit_detail::finite(z.parameter[i]))
                throw std::invalid_argument("Invalid hybrid derivative row");
        if(event)++s.events;
    }
    return s;
}
inline void require_finite(const Vector& v) {
    if(!implicit_detail::finite(v))throw SolveFailure("Nonfinite composed hybrid derivative");
}
}

// P_k = A_k P_{k-1}; B_k = A_k B_{k-1}+G_k.
// Events are differentiated BEFORE applying their outgoing jump.
inline HybridChainResult hybrid_chain(const std::vector<HybridDerivativeStage>& stages){
    const auto s=chain_detail::validate(stages);
    HybridChainResult out{Matrix(s.n,Vector(s.n)),Matrix(s.n,Vector(s.m)),{},{}};
    for(std::size_t i=0;i<s.n;++i)out.state[i][i]=1.;
    for(const auto& z:stages){
        if(!z.event_state.empty()){
            Vector e(s.n),p=z.event_parameter;
            for(std::size_t k=0;k<s.n;++k){
                for(std::size_t j=0;j<s.n;++j)e[j]+=z.event_state[k]*out.state[k][j];
                for(std::size_t j=0;j<s.m;++j)p[j]+=z.event_state[k]*out.parameter[k][j];
            }
            chain_detail::require_finite(e);chain_detail::require_finite(p);
            out.event_initial.push_back(std::move(e));
            out.event_parameter.push_back(std::move(p));
        }
        Matrix A(s.n,Vector(s.n)),B=z.parameter;
        for(std::size_t i=0;i<s.n;++i){
            for(std::size_t k=0;k<s.n;++k){
                for(std::size_t j=0;j<s.n;++j)A[i][j]+=z.state[i][k]*out.state[k][j];
                for(std::size_t j=0;j<s.m;++j)B[i][j]+=z.state[i][k]*out.parameter[k][j];
            }
            chain_detail::require_finite(A[i]);chain_detail::require_finite(B[i]);
        }
        out.state=std::move(A);out.parameter=std::move(B);
    }
    return out;
}

// Terminal objective gradient plus optional event-time objective weights.
// No division by an event Jacobian (reset may be rank deficient).
// This is reverse accumulation, not a time-reversed physical simulation.
inline HybridAdjointResult hybrid_adjoint(const std::vector<HybridDerivativeStage>& stages,
        Vector terminal_state,Vector direct_parameter,const Vector& event_weights){
    const auto s=chain_detail::validate(stages);
    if(terminal_state.size()!=s.n||direct_parameter.size()!=s.m||event_weights.size()!=s.events||
       !implicit_detail::finite(terminal_state)||!implicit_detail::finite(direct_parameter)||
       !implicit_detail::finite(event_weights))
        throw std::invalid_argument("Invalid hybrid objective derivatives");
    HybridAdjointResult out{std::move(terminal_state),std::move(direct_parameter)};
    auto event=s.events;
    for(auto it=stages.rbegin();it!=stages.rend();++it){
        const auto& z=*it;Vector prev(s.n);
        for(std::size_t i=0;i<s.n;++i){
            for(std::size_t j=0;j<s.n;++j)prev[j]+=z.state[i][j]*out.initial[i];
            for(std::size_t j=0;j<s.m;++j)out.parameter[j]+=z.parameter[i][j]*out.initial[i];
        }
        if(!z.event_state.empty()){
            const double w=event_weights[--event];
            for(std::size_t j=0;j<s.n;++j)prev[j]+=w*z.event_state[j];
            for(std::size_t j=0;j<s.m;++j)out.parameter[j]+=w*z.event_parameter[j];
        }
        chain_detail::require_finite(prev);chain_detail::require_finite(out.parameter);
        out.initial=std::move(prev);
    }
    return out;
}
}
