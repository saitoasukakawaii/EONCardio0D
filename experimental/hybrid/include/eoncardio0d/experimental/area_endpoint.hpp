#pragma once
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace eon::cardio::experimental {
// Exponential opening at frozen endpoint pressure + backward Euler momentum.
// The exact local graph avoids dividing by zero area and introduces no
// artificial leakage area, no pressure threshold, and no change to the
// positive-area momentum equation. Pressure is mmHg; geometry is CGS.
struct AreaEndpoint {
    double opening,area,flow,opening_dp,flow_dp;
};

inline void validate_area(const MynardValve& v) {
    for(double x:{v.amax,v.amin,v.length,v.rho,v.kvo,v.kvc})
        if(!std::isfinite(x))throw std::invalid_argument("Nonfinite Mynard parameters");
    if(!(v.amax>v.amin&&v.amin>=0&&v.length>0&&v.rho>0&&v.kvo>0&&v.kvc>0))
        throw std::invalid_argument("Invalid Mynard parameters");
}

inline AreaEndpoint area_endpoint(const MynardValve& v,double old_z,double old_q,
                                  double dp,double h) {
    validate_area(v);
    if(!std::isfinite(old_z)||old_z< -1e-12||old_z>1+1e-12||
       !std::isfinite(old_q)||!std::isfinite(dp)||!(std::isfinite(h)&&h>0))
        throw std::invalid_argument("Invalid local valve step");
    // Only accept rounding-sized violations of the invariant interval.
    old_z=std::clamp(old_z,0.,1.);
    if(v.amin==0&&old_z==0&&std::abs(old_q)>1e-10)
        throw std::invalid_argument("Nonzero history flow at zero area");
    constexpr double c=1333.22;
    const double p=c*dp,k=p>=0?v.kvo:v.kvc;
    const double exponent=-h*k*std::abs(p),decay=std::exp(exponent);
    const double z=p>=0?old_z+(1-old_z)*(-std::expm1(exponent)):old_z*decay;
    const double dz=h*c*k*(p>=0?(1-old_z)*decay:z);
    const double delta=v.amax-v.amin,area=v.amin+delta*z,da=delta*dz;
    if(area==0.)return {z,area,0.,dz,0.};
    // l(q-q_old)/h + q|q|/(2A) = A p/rho.
    // Multiply by A before solving the quadratic. Stable rational root
    // rather than subtracting two almost equal square roots.
    const double lambda=v.length/h,drive=lambda*old_q+area*p/v.rho;
    const double b=lambda*area;
    const double disc=std::hypot(b,std::sqrt(2.)*std::sqrt(area)*std::sqrt(std::abs(drive)));
    const double q=drive==0.?0.:drive*(2*area/(b+disc));
    const double denom=b+std::abs(q);
    const double dq=(area*area*c/v.rho+da*(2*area*p/v.rho+lambda*(old_q-q)))/denom;
    if(!std::isfinite(z)||!std::isfinite(q)||!std::isfinite(dz)||!std::isfinite(dq))
        throw std::runtime_error("Nonfinite Mynard endpoint");
    return {z,area,q,dz,dq};
}
} // namespace eon::cardio::experimental
