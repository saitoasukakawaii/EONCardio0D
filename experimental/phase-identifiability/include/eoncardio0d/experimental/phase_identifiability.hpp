#pragma once
#include <eoncardio0d/experimental/phase_adjoint.hpp>
#include <algorithm>
#include <cmath>
#include <functional>
#include <limits>
#include <stdexcept>

namespace eon::cardio::phase {

// Rank of the weighted data Jacobian, excluding priors/regularization.
// The number of reported singular values is min(observations,parameters).
struct RankOptions {
    double relative_cutoff=1e-8,absolute_cutoff=0.;
};
struct RankReport {
    Vector singular_values;
    std::size_t rank=0,nullity=0;
    double cutoff=0.;
    double full_column_condition=std::numeric_limits<double>::infinity();
    unsigned sweeps=0;
};

namespace identifiability_detail {
inline double column_norm(const Matrix& a,std::size_t j){
    double n=0.;
    for(const auto& row:a)n=std::hypot(n,row[j]);
    return n;
}
inline bool overlap(const Parameter& a,const Parameter& b){
    return a.kind==b.kind&&a.index==b.index&&
        (a.phase_index==b.phase_index||a.phase_index==all_phases||b.phase_index==all_phases);
}
}

// Direct one-sided Jacobi SVD: do not form J^T J, which squares the
// condition number. Transpose wide matrices so only min(m,n) columns
// need orthogonalization. Input is scaled to avoid overflow in rotations.
inline RankReport sensitivity_rank(const Matrix& jacobian,const RankOptions& options={}){
    using namespace identifiability_detail;
    if(!detail::ok(options.relative_cutoff)||options.relative_cutoff<=0.||options.relative_cutoff>=1.||
       !detail::ok(options.absolute_cutoff)||options.absolute_cutoff<0.||
       jacobian.empty()||jacobian.size()>64||jacobian.front().empty()||jacobian.front().size()>64)
        throw std::invalid_argument("Invalid rank dimensions or cutoffs");
    const auto m=jacobian.size(),n=jacobian.front().size();
    double scale=0.;
    for(const auto& row:jacobian){
        if(row.size()!=n||!detail::ok(row))throw std::invalid_argument("Ragged or nonfinite sensitivity matrix");
        for(double x:row)scale=std::max(scale,std::abs(x));
    }
    RankReport out;
    out.nullity=n;
    const auto cols=std::min(m,n),rows=std::max(m,n);
    out.singular_values=Vector(cols);
    out.cutoff=options.absolute_cutoff;
    if(scale==0.)return out;
    Matrix a(rows,Vector(cols));
    for(std::size_t i=0;i<m;++i)for(std::size_t j=0;j<n;++j)
        if(m>=n)a[i][j]=jacobian[i][j]/scale;
        else a[j][i]=jacobian[i][j]/scale;

    constexpr double orthogonal_tol=32.*std::numeric_limits<double>::epsilon();
    constexpr unsigned max_sweeps=100;
    bool converged=false;
    for(unsigned sweep=0;sweep<max_sweeps;++sweep){
        bool rotated=false;
        for(std::size_t p=0;p<cols;++p)for(std::size_t q=p+1;q<cols;++q){
            const double pn=column_norm(a,p),qn=column_norm(a,q);
            if(pn==0.||qn==0.)continue;
            double correlation=0.;
            for(const auto& row:a)correlation+=(row[p]/pn)*(row[q]/qn);
            correlation=std::clamp(correlation,-1.,1.);
            if(std::abs(correlation)<=orthogonal_tol)continue;
            const double largest=std::max(pn,qn),u=pn/largest,v=qn/largest;
            const double gamma=u*v*correlation;
            // A ratio below representable precision cannot affect a
            // numerically resolved singular value at ordinary cutoffs.
            if(gamma==0.)continue;
            const double delta=v*v-u*u;
            const double tangent=(2.*gamma)/(delta+std::copysign(std::hypot(delta,2.*gamma),delta));
            const double c=1./std::hypot(1.,tangent),s=c*tangent;
            if(s==0.)continue;
            for(auto& row:a){
                const double x=row[p],y=row[q];
                row[p]=c*x-s*y;row[q]=s*x+c*y;
            }
            rotated=true;
        }
        out.sweeps=sweep+1;
        if(!rotated){converged=true;break;}
    }
    if(!converged)throw std::runtime_error("Sensitivity Jacobi SVD did not converge");
    for(std::size_t j=0;j<cols;++j){
        out.singular_values[j]=column_norm(a,j)*scale;
        if(!detail::ok(out.singular_values[j]))throw std::runtime_error("Nonfinite singular value");
    }
    std::sort(out.singular_values.begin(),out.singular_values.end(),std::greater<double>());
    out.cutoff=std::max(options.absolute_cutoff,options.relative_cutoff*out.singular_values.front());
    for(double sigma:out.singular_values)if(sigma>out.cutoff)++out.rank;
    out.nullity=n-out.rank;
    if(out.rank==n)out.full_column_condition=out.singular_values.front()/out.singular_values.back();
    return out;
}

// Scales match the inverse coordinates: local log R/C derivatives or
// additive Vref in mL are multiplied by the supplied positive scale.
struct SensitivityCoordinate {
    Parameter parameter;
    double scale;
};
struct SensitivityObservation {
    std::size_t phase;
    unsigned step;
    ObservableKind kind;
    std::size_t index;
    double weight;
};
struct PhaseIdentifiability {
    Vector observations;
    Matrix weighted_jacobian;
    RankReport rank;
};

// One primal orbit, two reverse sweeps per observation. Every row is
// sqrt(weight) * dh/dz, including one-sided samples and signed transport.
// No priors are included: they must not masquerade as data identifiability.
inline PhaseIdentifiability periodic_identifiability(
        const Network& network,double inventory,const Grid& grid,
        const std::vector<SensitivityCoordinate>& coordinates,
        const std::vector<SensitivityObservation>& observations,
        const RankOptions& options={}){
    if(coordinates.empty()||coordinates.size()>64||observations.empty()||observations.size()>16)
        throw std::invalid_argument("Identifiability dimensions exceed adjoint limits");
    std::vector<Parameter> parameters;
    for(std::size_t j=0;j<coordinates.size();++j){
        const auto& x=coordinates[j];
        adjoint_detail::validate_parameter(network.config(),x.parameter);
        if(!detail::ok(x.scale)||x.scale<=0.)throw std::invalid_argument("Invalid sensitivity coordinate scale");
        for(std::size_t i=0;i<j;++i)
            if(identifiability_detail::overlap(x.parameter,coordinates[i].parameter))
                throw std::invalid_argument("Overlapping sensitivity coordinate");
        parameters.push_back(x.parameter);
    }
    std::vector<Objective> objectives;
    for(std::size_t i=0;i<observations.size();++i){
        const auto& o=observations[i];
        if(!detail::ok(o.weight)||o.weight<0.)throw std::invalid_argument("Invalid observation weight");
        objectives.push_back({"observation_"+std::to_string(i),
            {{o.phase,o.step,o.kind,o.index,0.,1.,LossKind::linear}}});
    }
    const auto adj=periodic_adjoint(network,inventory,grid,parameters,objectives);
    PhaseIdentifiability out;
    for(std::size_t i=0;i<observations.size();++i){
        const auto& result=adj.objectives.at(i);
        out.observations.push_back(result.value);
        Vector row=result.gradient;
        for(std::size_t j=0;j<coordinates.size();++j)
            row[j]=std::sqrt(observations[i].weight)*(row[j]*coordinates[j].scale);
        if(!detail::ok(row))throw std::runtime_error("Nonfinite weighted sensitivity");
        out.weighted_jacobian.push_back(std::move(row));
    }
    out.rank=sensitivity_rank(out.weighted_jacobian,options);
    return out;
}
} // namespace eon::cardio::phase
