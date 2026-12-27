#pragma once
#include <eoncardio0d/experimental/hydraulic_chamber.hpp>
#include <limits>

namespace eon::cardio::experimental::hydraulic {

// The optional linear outlet carries conductance*(p-reference) out of
// the chamber. Both source and outlet are signed.
struct Port {
    double k_m_pa, source_m3_s;
    double conductance_m3_s_pa=0, reference_pa=0;
};
struct Transport {
    double source_m3, outlet_m3, liquid_m3, wall_m3, path_m3;
    double net_m3() const { return source_m3-outlet_m3; }
    double residual_m3() const { return net_m3()-liquid_m3-wall_m3; }
};
struct Advance {
    State state;
    Transport transport;
    unsigned iterations;
    unsigned substeps=1;
};

namespace detail {
inline void check(Port p) {
    if(!(p.k_m_pa>0 && p.conductance_m3_s_pa>=0 &&
         std::isfinite(p.k_m_pa) && std::isfinite(p.source_m3_s) &&
         std::isfinite(p.conductance_m3_s_pa) && std::isfinite(p.reference_pa)))
        throw std::domain_error("invalid hydraulic port");
}

inline void check(Transport q) {
    for(double v:{q.source_m3,q.outlet_m3,q.liquid_m3,q.wall_m3,q.path_m3,
                  q.net_m3(),q.residual_m3()})
        if(!std::isfinite(v)) throw std::domain_error("nonfinite hydraulic transport");
}

struct Trial {
    State state, increment;
    Transport transport;
    double gradient, tolerance;
};

inline Trial trial(const Chamber& c,State base,double a,Port bc,double p) {
    // Eliminate the wall from the two implicit equations. Keep its
    // increment before addition to avoid losing a small displacement.
    const double theta=a/(c.properties().relaxation_s+a);
    const double de=theta*std::fma(bc.k_m_pa,p,-base.extension_m);
    const double dp=p-base.pressure_pa;
    const State x{p,base.extension_m+de};
    const auto m=c.coefficients(x);
    const double b=m.compressibility_pa_inv, db=m.derivative_pa_inv2;
    const double dw=theta*bc.k_m_pa;
    const double dc=m.area_m2*b*dw+m.volume_m3*db;
    const double da=c.curvature_m()*dw*(1+p*b)+m.area_m2*(b+p*db);
    const double load=a*bc.conductance_m3_s_pa;
    const double gradient=m.fluid_m3_pa+dc*dp+m.wall_m2*dw+da*de+load;
    // q dt = d[V*(1+p*b)] - V*p*db. The last integral is diagnostic
    // and must not be counted as a third contribution to q.
    const Transport q{a*bc.source_m3_s,load*(p-bc.reference_pa),
                      m.fluid_m3_pa*dp,m.wall_m2*de,-m.volume_m3*p*db*dp};
    check(q);
    const double scale=std::abs(q.source_m3)+load*(std::abs(p)+std::abs(bc.reference_pa))
                      +m.fluid_m3_pa*(std::abs(p)+std::abs(base.pressure_pa))
                      +m.wall_m2*theta*(std::abs(base.extension_m)+std::abs(bc.k_m_pa*p));
    if(!std::isfinite(scale) || !std::isfinite(gradient) || !(theta>0))
        throw std::domain_error("invalid hydraulic stage scale");
    return {x,{dp,de},q,gradient,64*std::numeric_limits<double>::epsilon()*scale};
}

struct Result {
    Trial point;
    unsigned iterations;
};

inline Result solve(const Chamber& c,State base,double a,Port bc,double guess) {
    check(bc);
    Trial point=trial(c,base,a,bc,guess);
    for(unsigned i=0;i<32;i++) {
        const double r=point.transport.residual_m3();
        if(!(point.gradient>0)) break;
        if(std::abs(r)<=point.tolerance) return {point,i};
        // Restrict Newton to the local positive-slope branch. A trial
        // may leave the domain, but a returned stage never may.
        bool decreased=false;
        double correction=r/point.gradient;
        for(unsigned j=0;j<32;j++,correction*=.5) {
            const double p=point.state.pressure_pa+correction;
            if(p==point.state.pressure_pa) break;
            try {
                const auto next=trial(c,base,a,bc,p);
                if(next.gradient>0 && std::abs(next.transport.residual_m3())<std::abs(r)) {
                    point=next;
                    decreased=true;
                    break;
                }
            } catch(const std::domain_error&) {
                // Retry with half the correction.
            }
        }
        if(!decreased) break;
    }
    throw std::runtime_error("hydraulic stage failed to converge, reduce step");
}
} // namespace detail

// Two-stage L-stable SDIRK2 (Alexander, 1977). Input is sampled at the
// two stage times. Split steps at input discontinuities. No state or
// cumulative transport is committed on failure.
template<class Drive>
Advance step(const Chamber& c,State initial,double time_s,double h_s,Drive&& drive) {
    constexpr double g=.29289321881345247560, ratio=(1-g)/g;
    const double a=g*h_s, mid=time_s+a, end=time_s+h_s;
    if(!(time_s<mid && mid<end && std::isfinite(time_s) && std::isfinite(end)))
        throw std::domain_error("invalid hydraulic time interval");
    (void)c.coefficients(initial);
    const auto first=detail::solve(c,initial,a,drive(mid),initial.pressure_pa);
    const auto d=first.point.increment;
    const State base{std::fma(ratio,d.pressure_pa,initial.pressure_pa),
                     std::fma(ratio,d.extension_m,initial.extension_m)};
    const auto last=detail::solve(c,base,a,drive(end),first.point.state.pressure_pa);
    const auto q=first.point.transport, r=last.point.transport;
    const Transport sum{std::fma(ratio,q.source_m3,r.source_m3),
                        std::fma(ratio,q.outlet_m3,r.outlet_m3),
                        std::fma(ratio,q.liquid_m3,r.liquid_m3),
                        std::fma(ratio,q.wall_m3,r.wall_m3),
                        std::fma(ratio,q.path_m3,r.path_m3)};
    detail::check(sum);
    return {last.point.state,sum,first.iterations+last.iterations};
}

// Optional first interval at initialization or just after a change in
// forcing. Grade the mesh near the left endpoint using the inverse trace
// of the frozen two-state decay matrix. This is a scale estimate, not
// local error control. The drive must return the right limit at time_s.
template<class Drive>
Advance step_after_change(const Chamber& c,State initial,double time_s,double h_s,Drive&& drive) {
    if(!(h_s>0 && std::isfinite(time_s) && std::isfinite(time_s+h_s)))
        throw std::domain_error("invalid hydraulic time interval");
    const auto m=c.coefficients(initial);
    const Port bc=drive(time_s);
    detail::check(bc);
    const double rate=(bc.conductance_m3_s_pa+
        m.wall_m2*bc.k_m_pa/c.properties().relaxation_s)/m.fluid_m3_pa
        +1/c.properties().relaxation_s;
    double h=h_s;
    unsigned levels=0;
    while(h*rate>.25) {
        if(++levels>48) throw std::domain_error("hydraulic startup time range too large");
        h*=.5;
    }
    auto result=step(c,initial,time_s,h,drive);
    for(unsigned i=0;i<levels;++i,h*=2) {
        const auto next=step(c,result.state,time_s+h,h,drive);
        auto& a=result.transport;
        const auto& b=next.transport;
        a.source_m3+=b.source_m3;
        a.outlet_m3+=b.outlet_m3;
        a.liquid_m3+=b.liquid_m3;
        a.wall_m3+=b.wall_m3;
        a.path_m3+=b.path_m3;
        detail::check(a);
        result.state=next.state;
        result.iterations+=next.iterations;
        result.substeps+=next.substeps;
    }
    return result;
}

} // namespace eon::cardio::experimental::hydraulic
