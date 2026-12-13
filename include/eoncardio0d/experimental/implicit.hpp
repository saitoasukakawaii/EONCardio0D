#pragma once

// Experimental small, smooth, index-1 residual systems. No dependency on the
// legacy Network implementation. All states/equations have explicit scales.
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <functional>
#include <limits>
#include <iterator>
#include <stdexcept>
#include <utility>
#include <vector>

namespace eon::cardio::experimental {
using Vector = std::vector<double>;
using Matrix = std::vector<Vector>;

struct SolveFailure : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct ResidualSystem {
    std::vector<bool> differential;
    Vector residual_scale;
    // Algebraic derivative entries are zero; F must not depend on them.
    std::function<Vector(double,const Vector&,const Vector&)> residual;
    // Optional combined step Jacobian: F_x + alpha F_xdot, in physical units.
    // The callback is NOT used for the mixed consistent-initialization solve.
    std::function<Matrix(double,const Vector&,const Vector&,double)> jacobian;
};

struct NewtonOptions {
    double scaled_residual_tolerance = 1e-10;
    double difference_relative_step = 1e-6;
    unsigned max_iterations = 30;
    unsigned max_backtracks = 16;
};
struct ImplicitState {
    double time_s = 0;
    Vector x, xdot;
    double scaled_residual = 0;
    unsigned iterations = 0;
    unsigned order = 0; // zero for initialization
};

namespace implicit_detail {
inline bool finite(const Vector& v) {
    return std::all_of(v.begin(),v.end(),[](double x){return std::isfinite(x);});
}
inline void validate(const ResidualSystem& s, const NewtonOptions& o) {
    if (s.differential.empty() || s.differential.size()!=s.residual_scale.size()
        || !s.residual || !finite(s.residual_scale)
        || std::any_of(s.residual_scale.begin(),s.residual_scale.end(),[](double v){return v<=0;})
        || !(o.scaled_residual_tolerance>0 && std::isfinite(o.scaled_residual_tolerance))
        || !(o.difference_relative_step>0 && o.difference_relative_step<.01)
        || o.max_iterations==0 || o.max_backtracks==0)
        throw std::invalid_argument("Invalid residual system or Newton options");
}
inline double norm(const Vector& v) {
    double n=0;
    for(double a:v) n=std::max(n,std::abs(a));
    return n;
}
inline Vector scaled(const ResidualSystem& s,double t,const Vector& x,const Vector& d) {
    if (!finite(x)||!finite(d)) throw SolveFailure("Nonfinite state");
    Vector f=s.residual(t,x,d);
    if(f.size()!=s.differential.size()) throw std::invalid_argument("Residual dimension mismatch");
    for(std::size_t i=0;i<f.size();++i) f[i]/=s.residual_scale[i];
    if(!finite(f)) throw SolveFailure("Nonfinite residual");
    return f;
}

// Scaled partial pivoting; deliberately dense for small 0D systems. Reject
// singular systems instead of silently regularizing algebraic constraints.
inline Vector linear_solve(Matrix a,Vector b) {
    const auto n=b.size();
    if(a.size()!=n || !finite(b)) throw std::invalid_argument("Invalid linear system");
    Vector scale(n);
    for(std::size_t i=0;i<n;++i) {
        if(a[i].size()!=n || !finite(a[i])) throw SolveFailure("Invalid Jacobian");
        scale[i]=norm(a[i]);
        if(scale[i]==0) throw SolveFailure("Zero Jacobian row");
    }
    for(std::size_t k=0;k<n;++k) {
        auto p=k;
        for(std::size_t i=k+1;i<n;++i)
            if(std::abs(a[i][k])/scale[i]>std::abs(a[p][k])/scale[p]) p=i;
        if(std::abs(a[p][k])/scale[p]<64*std::numeric_limits<double>::epsilon())
            throw SolveFailure("Singular or ill-conditioned Jacobian pivot");
        std::swap(a[k],a[p]); std::swap(b[k],b[p]); std::swap(scale[k],scale[p]);
        for(std::size_t i=k+1;i<n;++i) {
            const double f=a[i][k]/a[k][k];
            for(std::size_t j=k+1;j<n;++j) a[i][j]-=f*a[k][j];
            b[i]-=f*b[k];
            a[i][k]=0;
        }
    }
    Vector x(n);
    for(std::size_t k=n;k-->0;) {
        double v=b[k];
        for(std::size_t j=k+1;j<n;++j) v-=a[k][j]*x[j];
        x[k]=v/a[k][k];
    }
    if(!finite(x)) throw SolveFailure("Nonfinite Newton update");
    return x;
}

using Function=std::function<Vector(const Vector&)>;
using Derivative=std::function<Matrix(const Vector&)>;
inline Matrix finite_difference(const Function& f,const Vector& z,
                                const Vector& f0,double relative) {
    const auto n=z.size();
    Matrix a(n,Vector(n));
    for(std::size_t j=0;j<n;++j) {
        auto p=z,m=z;
        const double h=relative*std::max(1.,std::abs(z[j]));
        p[j]+=h; m[j]-=h;
        Vector fp,fm;
        bool plus=true,minus=true;
        try { fp=f(p); } catch(const SolveFailure&) { plus=false; }
                          catch(const std::domain_error&) { plus=false; }
        try { fm=f(m); } catch(const SolveFailure&) { minus=false; }
                          catch(const std::domain_error&) { minus=false; }
        if(!plus&&!minus) throw SolveFailure("No admissible difference direction");
        for(std::size_t i=0;i<n;++i) {
            if(plus&&minus) a[i][j]=(fp[i]-fm[i])/(p[j]-m[j]);
            else if(plus) a[i][j]=(fp[i]-f0[i])/(p[j]-z[j]);
            else a[i][j]=(f0[i]-fm[i])/(z[j]-m[j]);
        }
    }
    return a;
}
struct Root { Vector value; double error; unsigned iterations; };
inline Root newton(Vector z,const Function& f,const Derivative& jac,
                   const NewtonOptions& options) {
    Vector current=f(z);
    for(unsigned iter=0;;++iter) {
        const double error=norm(current);
        if(error<=options.scaled_residual_tolerance) return {std::move(z),error,iter};
        if(iter>=options.max_iterations) throw SolveFailure("Newton iteration limit");
        Matrix a=jac?jac(z):finite_difference(f,z,current,options.difference_relative_step);
        auto rhs=current;
        for(double& x:rhs) x=-x;
        const auto delta=linear_solve(std::move(a),std::move(rhs));
        bool accepted=false;
        double damping=1;
        for(unsigned k=0;k<options.max_backtracks;++k,damping*=.5) {
            auto trial=z;
            for(std::size_t i=0;i<z.size();++i) trial[i]+=damping*delta[i];
            try {
                auto candidate=f(trial);
                if(norm(candidate)<error || norm(candidate)<=options.scaled_residual_tolerance) {
                    z=std::move(trial); current=std::move(candidate); accepted=true; break;
                }
            } catch(const SolveFailure&) {} catch(const std::domain_error&) {}
        }
        if(!accepted) throw SolveFailure("Newton line search exhausted");
    }
}
inline void state_dimensions(const ResidualSystem& s,const ImplicitState& state) {
    const auto n=s.differential.size();
    if(state.x.size()!=n || state.xdot.size()!=n || !finite(state.x) ||
       !finite(state.xdot) || !std::isfinite(state.time_s))
        throw std::invalid_argument("Invalid implicit state");
}
} // namespace implicit_detail

// Keep differential coordinates fixed; solve for algebraic coordinates and
// differential derivatives together. Appropriate for regular index-1 systems.
inline ImplicitState consistent_initial(const ResidualSystem& s,double t,
        Vector x_guess,Vector derivative_guess,const NewtonOptions& o={}) {
    using namespace implicit_detail;
    validate(s,o);
    const auto n=s.differential.size();
    if(!std::isfinite(t)||x_guess.size()!=n||derivative_guess.size()!=n||
       !finite(x_guess)||!finite(derivative_guess))
        throw std::invalid_argument("Invalid consistent initialization input");
    Vector z(n);
    for(std::size_t i=0;i<n;++i)
        z[i]=s.differential[i]?derivative_guess[i]:x_guess[i];
    auto unpack=[&](const Vector& v) {
        Vector x=x_guess,d(n,0);
        for(std::size_t i=0;i<n;++i) {
            if(s.differential[i]) d[i]=v[i]; else x[i]=v[i];
        }
        return std::make_pair(std::move(x),std::move(d));
    };
    auto f=[&](const Vector& v) {auto a=unpack(v);return scaled(s,t,a.first,a.second);};
    const auto root=newton(std::move(z),f,{},o);
    auto a=unpack(root.value);
    return {t,std::move(a.first),std::move(a.second),root.error,root.iterations,0};
}

// Backward Euler (older == nullptr) or variable-step BDF2. Ratios >2
// explicitly restart with BE. No local truncation error claim is made.
inline ImplicitState implicit_step(const ResidualSystem& s,double t,
        const ImplicitState& previous,const ImplicitState* older=nullptr,
        const NewtonOptions& o={}) {
    using namespace implicit_detail;
    validate(s,o); state_dimensions(s,previous);
    const double h=t-previous.time_s;
    if(!(std::isfinite(t)&&std::isfinite(h)&&h>0)) throw std::invalid_argument("Invalid step");
    const auto n=s.differential.size();
    double a=1,b=-1,c=0;
    unsigned order=1;
    if(older) {
        state_dimensions(s,*older);
        const double old_h=previous.time_s-older->time_s;
        if(!(std::isfinite(old_h)&&old_h>0)) throw std::invalid_argument("Invalid BDF history");
        const double ratio=h/old_h;
        if(ratio<=2 && ratio>0) {
            a=(1+2*ratio)/(1+ratio); b=-(1+ratio); c=ratio*ratio/(1+ratio); order=2;
        }
    }
    auto derivative=[&](const Vector& x) {
        Vector d(n,0);
        for(std::size_t i=0;i<n;++i) if(s.differential[i]) {
            // Difference form avoids cancellation of the constant component.
            d[i]=(a*(x[i]-previous.x[i])+
                  (order==2?c*(older->x[i]-previous.x[i]):0.))/h;
        }
        return d;
    };
    (void)b; // coefficients satisfy a+b+c=0
    auto f=[&](const Vector& x){return scaled(s,t,x,derivative(x));};
    Derivative jac;
    if(s.jacobian) jac=[&](const Vector& x){
        auto j=s.jacobian(t,x,derivative(x),a/h);
        if(j.size()!=n) throw std::invalid_argument("Jacobian dimension mismatch");
        for(std::size_t i=0;i<n;++i) {
            if(j[i].size()!=n) throw std::invalid_argument("Jacobian dimension mismatch");
            for(double& v:j[i]) v/=s.residual_scale[i];
        }
        return j;
    };
    // Do not extrapolate beyond admissible bounds for the initial Newton guess.
    const auto root=newton(previous.x,f,jac,o);
    return {t,root.value,derivative(root.value),root.error,root.iterations,order};
}

// Recover a failed step by recursively bisecting; each recovery step restarts
// with BE. The input states are immutable and no partial output escapes if
// the full interval fails. This is failure control, not LTE adaptivity.
inline std::vector<ImplicitState> advance_with_retry(const ResidualSystem& s,double t,
        const ImplicitState& previous,const ImplicitState* older=nullptr,
        unsigned max_halvings=8,const NewtonOptions& o={}) {
    if(max_halvings>20) throw std::invalid_argument("Excessive retry depth");
    try {
        return {implicit_step(s,t,previous,older,o)};
    } catch(const SolveFailure&) {
        if(max_halvings==0) throw;
        const double mid=previous.time_s+(t-previous.time_s)*.5;
        if(!(mid>previous.time_s&&mid<t)) throw;
        auto left=advance_with_retry(s,mid,previous,nullptr,max_halvings-1,o);
        auto right=advance_with_retry(s,t,left.back(),nullptr,max_halvings-1,o);
        left.insert(left.end(),std::make_move_iterator(right.begin()),std::make_move_iterator(right.end()));
        return left;
    }
}
} // namespace eon::cardio::experimental
