#pragma once
#include <eoncardio0d/experimental/coupled_release.hpp>
#include <algorithm>
#include <cmath>
#include <complex>
#include <limits>
#include <stdexcept>

namespace eon::cardio::experimental {

namespace trajectory_detail {
inline void shape(const Matrix& a,std::size_t r,std::size_t c){
    if(a.size()!=r)throw std::invalid_argument("Trajectory matrix row mismatch");
    for(const auto& row:a)
        if(row.size()!=c||!implicit_detail::finite(row))
            throw std::invalid_argument("Trajectory matrix shape or finite mismatch");
}
inline Matrix multiply(const Matrix& a,const Matrix& b,std::size_t columns){
    const auto k=b.size();
    shape(a,a.size(),k);shape(b,k,columns);
    Matrix out(a.size(),Vector(columns));
    for(std::size_t i=0;i<a.size();++i)
        for(std::size_t j=0;j<k;++j)
            for(std::size_t c=0;c<columns;++c)out[i][c]+=a[i][j]*b[j][c];
    shape(out,out.size(),columns);
    return out;
}
inline void add(Matrix& a,const Matrix& b,std::size_t columns){
    shape(a,a.size(),columns);shape(b,a.size(),columns);
    for(std::size_t i=0;i<a.size();++i)
        for(std::size_t j=0;j<columns;++j)a[i][j]+=b[i][j];
    shape(a,a.size(),columns);
}
inline void transpose_add(Vector& y,const Matrix& a,const Vector& x){
    shape(a,x.size(),y.size());
    if(!implicit_detail::finite(x)||!implicit_detail::finite(y))
        throw std::invalid_argument("Nonfinite adjoint argument");
    for(std::size_t i=0;i<x.size();++i)
        for(std::size_t j=0;j<y.size();++j)y[j]+=a[i][j]*x[i];
    if(!implicit_detail::finite(y))throw SolveFailure("Nonfinite trajectory adjoint");
}
inline bool close(double a,double b,double tol){
    return std::isfinite(a)&&std::isfinite(b)&&std::abs(a-b)<=tol*(1+std::max(std::abs(a),std::abs(b)));
}
} // namespace trajectory_detail

// Fixed absolute request endpoints. No adaptive grid sensitivity or
// differentiation of more than one event inside a native request.
enum class NativeRequestKind { smooth, impact, lower_release };
struct NativeRequest {
    double end;
    NativeRequestKind kind;
    // Required for an event request: exact branch and event kind.
    std::string branch,event;
};
struct NativeStepMap {
    HybridNetwork::Advance accepted;
    Matrix state,parameter,net_state,net_parameter;
    Vector time_state,time_parameter;
};
struct NativeEventDerivative {
    HybridNetwork::Event event;
    Vector initial,parameter;
};
struct NativeTrajectory {
    HybridNetwork::State initial,final;
    std::vector<std::string> coordinates;
    std::vector<bool> differential;
    std::vector<BEParameter> parameters;
    std::vector<NativeStepMap> steps;
    Matrix state,parameter,net_state,net_parameter;
    Vector net_ml;
    std::vector<NativeEventDerivative> events;
};

// Run each native request once through its appropriate tangent API; the
// accepted endpoint is the only history of the next request. All derivatives
// are with respect to fixed initial differential history and fixed parameter
// ordering. Start in free charts only: arbitrary contact-history perturbations
// are not independent admissible directions.
inline NativeTrajectory native_trajectory(const HybridNetwork& net,
        const HybridNetwork::State& initial,const std::vector<NativeRequest>& requests,
        const std::vector<BEParameter>& parameters={},double root_tol=1e-11,
        const NewtonOptions& options={}){
    using namespace trajectory_detail;
    const std::size_t n=net.names().size(),m=parameters.size();
    if(requests.empty()||requests.size()>10000||n==0||n>128||m>128||
       !std::isfinite(root_tol)||root_tol<=0||root_tol>1e-9||
       initial.value.x.size()!=n||!implicit_detail::finite(initial.value.x))
        throw std::invalid_argument("Invalid native trajectory size or controls");
    for(auto mode:initial.modes)
        if(mode!=HybridNetwork::Mode::free)
            throw std::invalid_argument("Trajectory requires free initial leaflet chart");
    for(std::size_t j=0;j<m;++j){
        const auto& p=parameters[j];
        if(p.kind!=BEParameterKind::resistance&&p.kind!=BEParameterKind::prescribed_pressure&&
           p.kind!=BEParameterKind::leaflet_kp)
            throw std::invalid_argument("Unsupported trajectory parameter kind");
        for(std::size_t k=0;k<j;++k)
            if(p.kind==parameters[k].kind&&p.name==parameters[k].name)
                throw std::invalid_argument("Duplicate trajectory parameter");
    }
    NativeTrajectory out;
    out.initial=initial;out.final=initial;out.coordinates=net.names();out.parameters=parameters;
    out.state=Matrix(n,Vector(n));out.parameter=Matrix(n,Vector(m));
    const auto append=[&](auto z,const NativeRequest& request,bool event){
        if(z.coordinates!=out.coordinates||z.differential.size()!=n||
           (!out.differential.empty()&&z.differential!=out.differential))
            throw SolveFailure("Trajectory coordinate layout changed");
        if(out.steps.empty()){
            out.differential=z.differential;
            for(std::size_t i=0;i<n;++i)if(out.differential[i])out.state[i][i]=1.;
            const auto k=z.accepted.net_ml.size();
            out.net_ml=Vector(k);out.net_state=Matrix(k,Vector(n));out.net_parameter=Matrix(k,Vector(m));
        }
        const auto k=out.net_ml.size();
        shape(z.state,n,n);shape(z.parameter,n,m);
        shape(z.net_state,k,n);shape(z.net_parameter,k,m);
        if(z.accepted.state.value.x.size()!=n||!implicit_detail::finite(z.accepted.state.value.x)||
           !close(z.accepted.state.value.time_s,request.end,1e-12)||
           z.accepted.net_ml.size()!=k||!implicit_detail::finite(z.accepted.net_ml))
            throw SolveFailure("Invalid native trajectory endpoint or signed transport");
        if(event){
            if(z.accepted.events.size()!=1||z.accepted.substeps!=2||
               z.accepted.events[0].branch!=request.branch||z.accepted.events[0].kind!=request.event)
                throw SolveFailure("Native trajectory event signature changed");
        }else if(!z.accepted.events.empty()||z.accepted.substeps!=1)
            throw SolveFailure("Unexpected smooth request event or retry");
        auto tx=multiply(z.net_state,out.state,n);
        auto tp=multiply(z.net_state,out.parameter,m);add(tp,z.net_parameter,m);
        add(out.net_state,tx,n);add(out.net_parameter,tp,m);
        for(std::size_t i=0;i<k;++i)out.net_ml[i]+=z.accepted.net_ml[i];
        if(!implicit_detail::finite(out.net_ml))throw SolveFailure("Nonfinite trajectory transport");
        auto ax=multiply(z.state,out.state,n);
        auto ap=multiply(z.state,out.parameter,m);add(ap,z.parameter,m);
        out.state=std::move(ax);out.parameter=std::move(ap);
        out.final=z.accepted.state;
        out.steps.push_back({std::move(z.accepted),std::move(z.state),std::move(z.parameter),
            std::move(z.net_state),std::move(z.net_parameter),{},{}});
    };
    const auto append_event=[&](auto z,const NativeRequest& request){
        if(z.accepted.events.size()!=1||z.time_state.size()!=n||z.time_parameter.size()!=m||
           !implicit_detail::finite(z.time_state)||!implicit_detail::finite(z.time_parameter))
            throw SolveFailure("Invalid native event tangent");
        // First step uses the same differential identity as append.
        Matrix seed=out.state;
        if(out.steps.empty()){
            if(z.differential.size()!=n)throw SolveFailure("Invalid first event layout");
            for(std::size_t i=0;i<n;++i)if(z.differential[i])seed[i][i]=1.;
        }
        NativeEventDerivative e{z.accepted.events.front(),Vector(n),z.time_parameter};
        transpose_add(e.initial,seed,z.time_state);
        transpose_add(e.parameter,out.parameter,z.time_state);
        auto time_state=z.time_state,time_parameter=z.time_parameter;
        append(std::move(z),request,true);
        out.steps.back().time_state=std::move(time_state);
        out.steps.back().time_parameter=std::move(time_parameter);
        out.events.push_back(std::move(e));
    };
    for(const auto& r:requests){
        if(!std::isfinite(r.end)||r.end<=out.final.value.time_s)
            throw std::invalid_argument("Native trajectory endpoints must increase");
        if(r.kind==NativeRequestKind::smooth){
            if(!r.branch.empty()||!r.event.empty())throw std::invalid_argument("Unexpected smooth event label");
            append(HybridBETangent::linearize(net,out.final,r.end,parameters,options),r,false);
        }else if(r.kind==NativeRequestKind::impact){
            if(r.branch.empty()||(r.event!="upper_impact"&&r.event!="lower_impact"))
                throw std::invalid_argument("Explicit impact signature required");
            append_event(HybridBETangent::coupled_impact(net,out.final,r.end,parameters,root_tol,options),r);
        }else if(r.kind==NativeRequestKind::lower_release){
            if(r.branch.empty()||r.event!="lower_release")
                throw std::invalid_argument("Explicit lower release signature required");
            append_event(HybridBETangent::coupled_release(net,out.final,r.end,parameters,root_tol,options),r);
        }else throw std::invalid_argument("Unknown native request kind");
    }
    return out;
}

// Discrete objective cotangents for each accepted endpoint and each signed
// branch-integral increment. Optional event-time cotangent is local to that
// request. The reverse sweep never differentiates Newton iterations.
struct NativeStepObjective {
    Vector endpoint,transport;
    double event_time=0.;
};
struct NativeGradient {Vector initial,parameter;};
inline NativeGradient native_adjoint(const NativeTrajectory& t,
        const Vector& terminal,const std::vector<NativeStepObjective>& objectives){
    using namespace trajectory_detail;
    const auto n=t.coordinates.size(),m=t.parameters.size(),k=t.net_ml.size();
    if(t.steps.empty()||t.differential.size()!=n||terminal.size()!=n||
       !implicit_detail::finite(terminal)||objectives.size()!=t.steps.size())
        throw std::invalid_argument("Invalid native adjoint objective layout");
    Vector lambda=terminal,gradient(m);
    for(std::size_t j=t.steps.size();j>0;--j){
        const auto& s=t.steps[j-1];const auto& o=objectives[j-1];
        if(o.endpoint.size()!=n||o.transport.size()!=k||!implicit_detail::finite(o.endpoint)||
           !implicit_detail::finite(o.transport)||!std::isfinite(o.event_time)||
           (o.event_time!=0.&&(s.time_state.size()!=n||s.time_parameter.size()!=m)))
            throw std::invalid_argument("Invalid native step objective");
        for(std::size_t i=0;i<n;++i)lambda[i]+=o.endpoint[i];
        Vector previous(n);
        transpose_add(previous,s.state,lambda);transpose_add(gradient,s.parameter,lambda);
        transpose_add(previous,s.net_state,o.transport);transpose_add(gradient,s.net_parameter,o.transport);
        if(o.event_time!=0.){
            for(std::size_t i=0;i<n;++i)previous[i]+=o.event_time*s.time_state[i];
            for(std::size_t i=0;i<m;++i)gradient[i]+=o.event_time*s.time_parameter[i];
        }
        lambda=std::move(previous);
    }
    for(std::size_t i=0;i<n;++i)if(!t.differential[i])lambda[i]=0.;
    if(!implicit_detail::finite(lambda)||!implicit_detail::finite(gradient))
        throw SolveFailure("Nonfinite native objective gradient");
    return {std::move(lambda),std::move(gradient)};
}

// Fixed-phase closed-orbit map on an explicitly supplied invariant tangent
// subspace. Basis B and left inverse L use full native coordinate layout.
// Algebraic coordinates and accumulated external exchange are not independent
// phase coordinates. Their state closure is checked except the latter ledger.
struct NativePeriodMap {
    Matrix monodromy,parameter;
    double closure_error=0.,invariance_error=0.;
};
inline NativePeriodMap native_period_map(const NativeTrajectory& t,double period,
        const Matrix& basis,const Matrix& left_inverse,double tolerance=1e-8){
    using namespace trajectory_detail;
    const auto n=t.coordinates.size(),m=t.parameters.size(),d=left_inverse.size();
    if(t.steps.empty()||n==0||d==0||d>n||t.differential.size()!=n||
       !std::isfinite(period)||period<=0||!std::isfinite(tolerance)||tolerance<=0||tolerance>1e-4||
       t.initial.value.x.size()!=n||t.final.value.x.size()!=n||
       t.initial.modes!=t.final.modes||
       !close(t.final.value.time_s-t.initial.value.time_s,period,tolerance))
        throw std::invalid_argument("Invalid fixed-phase orbit or period");
    shape(basis,n,d);shape(left_inverse,d,n);shape(t.state,n,n);shape(t.parameter,n,m);
    NativePeriodMap out;
    for(std::size_t i=0;i<n;++i){
        const bool ledger=t.coordinates[i]=="external_net_ml";
        if(!ledger){
            const double a=t.initial.value.x[i],b=t.final.value.x[i];
            if(!close(a,b,tolerance))throw SolveFailure("Periodic state is not closed");
            out.closure_error=std::max(out.closure_error,std::abs(a-b)/(1+std::max(std::abs(a),std::abs(b))));
        }
        if(!t.differential[i]||ledger)
            for(std::size_t j=0;j<d;++j)
                if(basis[i][j]!=0.||left_inverse[j][i]!=0.)
                    throw std::invalid_argument("Phase basis includes algebraic or ledger coordinate");
    }
    const auto identity=multiply(left_inverse,basis,d);
    for(std::size_t i=0;i<d;++i)for(std::size_t j=0;j<d;++j)
        if(!close(identity[i][j],i==j?1.:0.,tolerance))
            throw std::invalid_argument("Phase basis lacks left inverse");
    const auto mapped=multiply(t.state,basis,d);
    out.monodromy=multiply(left_inverse,mapped,d);
    out.parameter=multiply(left_inverse,t.parameter,m);
    const auto projected=multiply(basis,out.monodromy,d);
    const auto projected_p=multiply(basis,out.parameter,m);
    // Reject omitted active differential directions; no invented projection
    // of an unconstrained orbit. Ignore algebraic outputs and the ledger.
    for(std::size_t i=0;i<n;++i)if(t.differential[i]&&t.coordinates[i]!="external_net_ml"){
        for(std::size_t j=0;j<d;++j){
            if(!close(mapped[i][j],projected[i][j],tolerance))
                throw SolveFailure("Phase subspace is not invariant under the map");
            out.invariance_error=std::max(out.invariance_error,std::abs(mapped[i][j]-projected[i][j]));
        }
        for(std::size_t j=0;j<m;++j)
            if(!close(t.parameter[i][j],projected_p[i][j],tolerance))
                throw SolveFailure("Parameter forcing leaves phase subspace");
    }
    return out;
}

// Only 1x1/2x2 spectra are exact here. For larger matrices the infinity
// norm is an upper bound, not an eigenvalue or an instability claim.
struct NativeFloquet {
    std::vector<std::complex<double>> multipliers;
    double norm_bound=0.,spectral_radius=std::numeric_limits<double>::quiet_NaN();
    bool exact_spectrum=false;
    enum class Verdict { stable, unstable, inconclusive };
    Verdict verdict=Verdict::inconclusive;
};
inline NativeFloquet native_floquet(const NativePeriodMap& p,double margin=1e-8){
    using namespace trajectory_detail;
    const auto d=p.monodromy.size();
    if(d==0||!std::isfinite(margin)||margin<=0||margin>=1)
        throw std::invalid_argument("Invalid Floquet controls");
    shape(p.monodromy,d,d);
    NativeFloquet out;
    for(const auto& row:p.monodromy){
        double sum=0.;for(double x:row)sum+=std::abs(x);
        if(!std::isfinite(sum))throw SolveFailure("Nonfinite monodromy bound");
        out.norm_bound=std::max(out.norm_bound,sum);
    }
    if(d==1){out.multipliers.emplace_back(p.monodromy[0][0],0.);out.exact_spectrum=true;}
    if(d==2){
        // Scale before the discriminant to avoid unnecessary overflow.
        const double scale=out.norm_bound==0.?1.:out.norm_bound;
        const double a=p.monodromy[0][0]/scale,b=p.monodromy[0][1]/scale,
            c=p.monodromy[1][0]/scale,e=p.monodromy[1][1]/scale;
        const double trace=a+e,det=a*e-b*c,disc=(a-e)*(a-e)+4*b*c;
        if(disc>=0.){
            const double q=.5*(trace+std::copysign(std::sqrt(disc),trace));
            out.multipliers.emplace_back(scale*q,0.);
            out.multipliers.emplace_back(scale*(q==0.?0.:det/q),0.);
        }else{
            out.multipliers.emplace_back(scale*.5*trace,scale*.5*std::sqrt(-disc));
            out.multipliers.push_back(std::conj(out.multipliers.front()));
        }
        out.exact_spectrum=true;
    }
    if(out.exact_spectrum){
        out.spectral_radius=0.;
        for(const auto& z:out.multipliers){
            const double mag=std::abs(z);
            if(!std::isfinite(mag))throw SolveFailure("Nonfinite Floquet multiplier");
            out.spectral_radius=std::max(out.spectral_radius,mag);
        }
        if(out.spectral_radius<1-margin)out.verdict=NativeFloquet::Verdict::stable;
        else if(out.spectral_radius>1+margin)out.verdict=NativeFloquet::Verdict::unstable;
    }else if(out.norm_bound<1-margin)out.verdict=NativeFloquet::Verdict::stable;
    return out;
}

// Fixed-point sensitivity: (I-M) dy*/dp = dPhi/dp. Solve only a
// nonsingular reduced chart and check the residual for each RHS.
inline Matrix native_periodic_parameter(const NativePeriodMap& p,double tolerance=1e-9){
    using namespace trajectory_detail;
    const auto d=p.monodromy.size();
    if(d==0||p.parameter.size()!=d||!std::isfinite(tolerance)||tolerance<=0||tolerance>1e-4)
        throw std::invalid_argument("Invalid periodic sensitivity controls");
    const auto m=p.parameter[0].size();shape(p.monodromy,d,d);shape(p.parameter,d,m);
    Matrix a=p.monodromy,out(d,Vector(m));
    for(std::size_t i=0;i<d;++i)for(std::size_t j=0;j<d;++j)
        a[i][j]=(i==j?1.:0.)-a[i][j];
    // A neutral direction must not masquerade as an identifiable orbit.
    // Explicit inverse norm estimate guards ill-conditioned I-M.
    double norm=0.;Vector inverse_rows(d);
    for(const auto& row:a){double sum=0.;for(double x:row)sum+=std::abs(x);norm=std::max(norm,sum);}
    for(std::size_t j=0;j<d;++j){
        Vector e(d);e[j]=1.;const auto z=implicit_detail::linear_solve(a,std::move(e));
        for(std::size_t i=0;i<d;++i)inverse_rows[i]+=std::abs(z[i]);
    }
    const double inv=*std::max_element(inverse_rows.begin(),inverse_rows.end());
    if(!std::isfinite(norm*inv)||norm*inv>1/tolerance||inv>1/tolerance)
        throw SolveFailure("Ill-conditioned periodic fixed-point tangent");
    for(std::size_t j=0;j<m;++j){
        Vector rhs(d);for(std::size_t i=0;i<d;++i)rhs[i]=p.parameter[i][j];
        const auto z=implicit_detail::linear_solve(a,rhs);
        for(std::size_t i=0;i<d;++i)out[i][j]=z[i];
        for(std::size_t i=0;i<d;++i){
            double residual=-rhs[i];for(std::size_t k=0;k<d;++k)residual+=a[i][k]*z[k];
            if(!close(residual,0.,tolerance*(1+std::abs(rhs[i]))))
                throw SolveFailure("Periodic fixed-point tangent residual");
        }
    }
    shape(out,d,m);return out;
}

enum class NativeObservationKind { endpoint, signed_transport, event_time };
struct NativeObservation {
    NativeObservationKind kind;
    std::size_t index;
    double target,sigma;
};
struct NativeLeastSquares {
    Vector residual,gradient;
    Matrix jacobian;
    double objective=0.;
};
// Weighted least squares in named parameter order, fixed initial history.
// dp_dq maps optimizer coordinates to physical parameters (e.g. log p).
// No hidden unit conversion, optimization, or parameter-identifiability claim.
inline NativeLeastSquares native_least_squares(const NativeTrajectory& t,
        const std::vector<NativeObservation>& observations,const Vector& dp_dq){
    using namespace trajectory_detail;
    const auto n=t.coordinates.size(),m=t.parameters.size(),k=t.net_ml.size();
    if(t.steps.empty()||observations.empty()||dp_dq.size()!=m||!implicit_detail::finite(dp_dq)||
       t.final.value.x.size()!=n)
        throw std::invalid_argument("Invalid native inverse observation layout");
    shape(t.parameter,n,m);shape(t.net_parameter,k,m);
    NativeLeastSquares out;out.gradient=Vector(m);
    for(const auto& o:observations){
        if(!std::isfinite(o.target)||!std::isfinite(o.sigma)||o.sigma<=0)
            throw std::invalid_argument("Invalid inverse target or uncertainty");
        double value=0.;Vector row;
        if(o.kind==NativeObservationKind::endpoint&&o.index<n){
            value=t.final.value.x[o.index];row=t.parameter[o.index];
        }else if(o.kind==NativeObservationKind::signed_transport&&o.index<k){
            value=t.net_ml[o.index];row=t.net_parameter[o.index];
        }else if(o.kind==NativeObservationKind::event_time&&o.index<t.events.size()){
            value=t.events[o.index].event.t;row=t.events[o.index].parameter;
        }else throw std::invalid_argument("Unknown native inverse observation");
        if(row.size()!=m||!implicit_detail::finite(row))throw SolveFailure("Invalid observation tangent");
        const double r=(value-o.target)/o.sigma;
        out.residual.push_back(r);out.objective+=.5*r*r;
        for(std::size_t j=0;j<m;++j){row[j]*=dp_dq[j]/o.sigma;out.gradient[j]+=row[j]*r;}
        out.jacobian.push_back(std::move(row));
    }
    shape(out.jacobian,observations.size(),m);
    if(!std::isfinite(out.objective)||!implicit_detail::finite(out.residual)||!implicit_detail::finite(out.gradient))
        throw SolveFailure("Nonfinite native least squares");
    return out;
}
} // namespace eon::cardio::experimental
