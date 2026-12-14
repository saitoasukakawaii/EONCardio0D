#pragma once
#include <eoncardio0d/experimental/implicit.hpp>

namespace eon::cardio::experimental {

// Continuous-time differential-coordinate event derivative. Call only
// at an isolated transversal guard, with consistent pre/post vector
// fields, after algebraic variables have been eliminated. A discrete
// BE event root has a different derivative at finite time step.
struct SaltationInput {
    Vector f_minus,f_plus,guard_x,reset_time,guard_parameter;
    Matrix reset_x,reset_parameter;
    double guard_time=0.;
    double min_guard_rate=1e-10;
    double relative_guard_rate=1e-9;
};
struct SaltationMap {
    Matrix state,parameter;
    Vector event_state,event_parameter;
    double guard_rate=0.;
};
inline SaltationMap saltation(const SaltationInput& a){
    const auto n=a.f_minus.size(),m=a.guard_parameter.size();
    if(!n||a.f_plus.size()!=n||a.guard_x.size()!=n||a.reset_time.size()!=n||
       a.reset_x.size()!=n||a.reset_parameter.size()!=n||
       !implicit_detail::finite({a.guard_time,a.min_guard_rate,a.relative_guard_rate})||
       !(a.min_guard_rate>0&&a.relative_guard_rate>0&&a.relative_guard_rate<1))
        throw std::invalid_argument("Invalid saltation dimensions or controls");
    for(const auto* v:{&a.f_minus,&a.f_plus,&a.guard_x,&a.reset_time,&a.guard_parameter})
        if(!implicit_detail::finite(*v))throw std::invalid_argument("Nonfinite saltation input");
    double rate=a.guard_time,scale=std::abs(a.guard_time);
    for(std::size_t i=0;i<n;++i){
        if(a.reset_x[i].size()!=n||a.reset_parameter[i].size()!=m||
           !implicit_detail::finite(a.reset_x[i])||!implicit_detail::finite(a.reset_parameter[i]))
            throw std::invalid_argument("Invalid reset Jacobian");
        const double d=a.guard_x[i]*a.f_minus[i];
        rate+=d;scale+=std::abs(d);
    }
    if(!std::isfinite(rate)||!std::isfinite(scale)||
       std::abs(rate)<=std::max(a.min_guard_rate,a.relative_guard_rate*scale))
        throw SolveFailure("Grazing or ill-conditioned saltation guard");
    SaltationMap z{a.reset_x,a.reset_parameter,Vector(n),Vector(m),rate};
    for(std::size_t j=0;j<n;++j)z.event_state[j]=-a.guard_x[j]/rate;
    for(std::size_t j=0;j<m;++j)z.event_parameter[j]=-a.guard_parameter[j]/rate;
    for(std::size_t i=0;i<n;++i){
        double jump=a.f_plus[i]-a.reset_time[i];
        for(std::size_t j=0;j<n;++j)jump-=a.reset_x[i][j]*a.f_minus[j];
        for(std::size_t j=0;j<n;++j)z.state[i][j]-=jump*z.event_state[j];
        for(std::size_t j=0;j<m;++j)z.parameter[i][j]-=jump*z.event_parameter[j];
        if(!implicit_detail::finite(z.state[i])||!implicit_detail::finite(z.parameter[i]))
            throw SolveFailure("Nonfinite saltation derivative");
    }
    if(!implicit_detail::finite(z.event_state)||!implicit_detail::finite(z.event_parameter))
        throw SolveFailure("Nonfinite event derivative");
    return z;
}
struct SaltationUpdate {
    Matrix sensitivity;
    Vector event_time_derivative;
};
// Apply to fixed-time incoming sensitivity columns. Event time derivative
// and outgoing fixed-time sensitivity are distinct quantities.
inline SaltationUpdate apply_saltation(const SaltationMap& z,const Matrix& incoming){
    const auto n=z.event_state.size(),m=z.event_parameter.size();
    if(!n||incoming.size()!=n||z.state.size()!=n||z.parameter.size()!=n||
       !implicit_detail::finite(z.event_state)||!implicit_detail::finite(z.event_parameter))
        throw std::invalid_argument("Invalid saltation application");
    for(std::size_t i=0;i<n;++i)
        if(incoming[i].size()!=m||z.state[i].size()!=n||z.parameter[i].size()!=m||
           !implicit_detail::finite(incoming[i])||!implicit_detail::finite(z.state[i])||!implicit_detail::finite(z.parameter[i]))
            throw std::invalid_argument("Invalid sensitivity dimensions");
    SaltationUpdate out{z.parameter,z.event_parameter};
    for(std::size_t j=0;j<m;++j){
        for(std::size_t k=0;k<n;++k)out.event_time_derivative[j]+=z.event_state[k]*incoming[k][j];
        for(std::size_t i=0;i<n;++i)
            for(std::size_t k=0;k<n;++k)out.sensitivity[i][j]+=z.state[i][k]*incoming[k][j];
    }
    if(!implicit_detail::finite(out.event_time_derivative))throw SolveFailure("Nonfinite event sensitivity");
    for(const auto& row:out.sensitivity)if(!implicit_detail::finite(row))
        throw SolveFailure("Nonfinite outgoing sensitivity");
    return out;
}
}
