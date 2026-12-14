#pragma once
#include <lapacke.h>
#include <algorithm>
#include <cmath>
#include <complex>
#include <limits>
#include <stdexcept>
#include <vector>

namespace eon::cardio::experimental {

struct FloquetLapackOptions {
    double margin=1e-8;
    double residual_tolerance=1e-11;
    double min_reciprocal_condition=1e-6;
};
struct FloquetLapackSpectrum {
    enum class Verdict { inconclusive, norm_stable, estimated_stable, estimated_unstable };
    std::vector<std::complex<double>> multipliers;
    std::vector<double> right_residual,left_residual,reciprocal_condition;
    double spectral_radius=0.,norm_bound=0.,max_residual=0.,min_condition=1.;
    double ambiguity_band=std::numeric_limits<double>::infinity();
    Verdict verdict=Verdict::inconclusive;
};

// Optional LAPACKE backend. It estimates the spectrum of the supplied discrete
// monodromy only; the caller must establish orbit and tangent-chart validity.
// The ambiguity band is a numerical screening heuristic, not a certified
// eigenvalue enclosure. Only the induced norm test is a sufficient bound.
inline FloquetLapackSpectrum checked_floquet_spectrum(
        const std::vector<std::vector<double>>& matrix,
        const FloquetLapackOptions& opt={}) {
    using Complex=std::complex<double>;
    const auto n=matrix.size();
    if(n==0||n>128||!std::isfinite(opt.margin)||opt.margin<=0||opt.margin>=1||
       !std::isfinite(opt.residual_tolerance)||opt.residual_tolerance<=0||opt.residual_tolerance>1e-4||
       !std::isfinite(opt.min_reciprocal_condition)||opt.min_reciprocal_condition<=0||
       opt.min_reciprocal_condition>1)
        throw std::invalid_argument("Invalid Floquet spectrum size or controls");
    double scale=0.;
    for(const auto& row:matrix){
        if(row.size()!=n)throw std::invalid_argument("Nonsquare monodromy");
        for(double x:row){
            if(!std::isfinite(x))throw std::invalid_argument("Nonfinite monodromy");
            scale=std::max(scale,std::abs(x));
        }
    }
    if(scale==0.)scale=1.;
    // Explicit column-major buffer; LAPACKE overwrites the matrix.
    std::vector<double> a(n*n),wr(n),wi(n),left(n*n),right(n*n);
    std::vector<double> rows(n),cols(n);
    for(std::size_t j=0;j<n;++j)for(std::size_t i=0;i<n;++i){
        a[i+n*j]=matrix[i][j]/scale;
        rows[i]+=std::abs(a[i+n*j]);cols[j]+=std::abs(a[i+n*j]);
    }
    const auto original=a;
    const double norm=*std::max_element(rows.begin(),rows.end());
    const double transpose_norm=*std::max_element(cols.begin(),cols.end());
    FloquetLapackSpectrum out;
    out.norm_bound=scale*norm;
    if(!std::isfinite(out.norm_bound))throw std::runtime_error("Monodromy norm overflow");
    const auto dim=static_cast<lapack_int>(n);
    const auto info=LAPACKE_dgeev(LAPACK_COL_MAJOR,'V','V',dim,a.data(),dim,
                                 wr.data(),wi.data(),left.data(),dim,right.data(),dim);
    if(info!=0)throw std::runtime_error("LAPACKE_dgeev failed to return a full spectrum");
    const auto vector_at=[&](const std::vector<double>& data,std::size_t j){
        std::vector<Complex> v(n);
        if(wi[j]==0.){
            for(std::size_t i=0;i<n;++i)v[i]=Complex(data[i+n*j],0.);
        }else{
            const bool positive=wi[j]>0.;
            if((positive&&j+1>=n)||(!positive&&j==0))throw std::runtime_error("Invalid conjugate pair");
            const auto k=positive?j:j-1;
            if(wr[k]!=wr[k+1]||wi[k]<=0.||wi[k+1]!=-wi[k])
                throw std::runtime_error("Invalid LAPACK conjugate encoding");
            for(std::size_t i=0;i<n;++i)v[i]=Complex(data[i+n*k],(positive?1.:-1.)*data[i+n*(k+1)]);
        }
        return v;
    };
    const auto residual=[&](const std::vector<Complex>& v,Complex lambda,bool transpose){
        double vn=0.,rn=0.;
        for(std::size_t i=0;i<n;++i){
            if(!std::isfinite(std::abs(v[i])))throw std::runtime_error("Nonfinite eigenvector");
            vn=std::max(vn,std::abs(v[i]));
            Complex r=-lambda*v[i];
            for(std::size_t j=0;j<n;++j)r+=(transpose?original[j+n*i]:original[i+n*j])*v[j];
            const double e=std::abs(r);
            if(!std::isfinite(e))throw std::runtime_error("Nonfinite eigenpair residual");
            rn=std::max(rn,e);
        }
        if(vn==0.)throw std::runtime_error("Zero eigenvector");
        const double den=((transpose?transpose_norm:norm)+std::abs(lambda))*vn;
        if(den==0.)return rn==0.?0.:std::numeric_limits<double>::infinity();
        return rn/den;
    };
    for(std::size_t j=0;j<n;++j){
        const Complex lambda(wr[j],wi[j]);
        const Complex value=scale*lambda;
        if(!std::isfinite(std::abs(lambda))||!std::isfinite(std::abs(value)))
            throw std::runtime_error("Nonfinite Floquet multiplier");
        const auto v=vector_at(right,j),w=vector_at(left,j);
        const double rr=residual(v,lambda,false),lr=residual(w,std::conj(lambda),true);
        if(!std::isfinite(rr)||!std::isfinite(lr)||std::max(rr,lr)>opt.residual_tolerance)
            throw std::runtime_error("Floquet eigenpair residual exceeds tolerance");
        Complex dot=0.;double v2=0.,w2=0.;
        for(std::size_t i=0;i<n;++i){dot+=std::conj(w[i])*v[i];v2+=std::norm(v[i]);w2+=std::norm(w[i]);}
        if(!std::isfinite(v2)||!std::isfinite(w2)||v2<=0.||w2<=0.)
            throw std::runtime_error("Invalid eigenvector norm");
        const double raw_condition=std::abs(dot)/(std::sqrt(v2)*std::sqrt(w2));
        if(!std::isfinite(raw_condition))throw std::runtime_error("Invalid eigenpair conditioning");
        const double cond=std::min(1.,raw_condition);
        out.multipliers.push_back(value);out.right_residual.push_back(rr);out.left_residual.push_back(lr);
        out.reciprocal_condition.push_back(cond);
        out.min_condition=std::min(out.min_condition,cond);
        out.max_residual=std::max({out.max_residual,rr,lr});
        out.spectral_radius=std::max(out.spectral_radius,std::abs(value));
    }
    // Existing induced-norm sufficient condition remains independent of the
    // eigenvector conditioning. The estimated spectral verdict is deliberately
    // withheld for near-defective or nearly neutral spectra.
    if(out.norm_bound<1-opt.margin)out.verdict=FloquetLapackSpectrum::Verdict::norm_stable;
    if(out.min_condition>=opt.min_reciprocal_condition){
        const double eps=std::numeric_limits<double>::epsilon();
        const double heuristic=(out.max_residual+16.*static_cast<double>(n)*eps)
            * std::max({1.,out.norm_bound,out.spectral_radius})/out.min_condition;
        if(std::isfinite(heuristic)){
            out.ambiguity_band=std::max(opt.margin,heuristic);
            if(out.verdict!=FloquetLapackSpectrum::Verdict::norm_stable){
                if(out.spectral_radius<1-out.ambiguity_band)
                    out.verdict=FloquetLapackSpectrum::Verdict::estimated_stable;
                else if(out.spectral_radius-1>out.ambiguity_band)
                    out.verdict=FloquetLapackSpectrum::Verdict::estimated_unstable;
            }
        }
    }
    return out;
}
} // namespace eon::cardio::experimental
