#pragma once
#include <eoncardio0d/core.hpp>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace eon::cardio::experimental::hydraulic {

// SI unless a field carries a different unit. Diameter compliance is a
// displacement per unit pressure, not volumetric compliance.
// Rosalia et al. (2021), doi:10.1002/adts.202000216, variable C element.
struct Properties {
    double diameter_m, length_m, relaxation_s, liquid_bulk_pa;
    double air_ratio, heat_ratio, atmosphere_pa=101325.;
};
struct State {
    double pressure_pa, extension_m;
};
struct Coefficients {
    double volume_m3, area_m2; // cylindrical volume and d(volume)/d(diameter)
    double compressibility_pa_inv, derivative_pa_inv2;
    double fluid_m3_pa, wall_m2; // q = fluid*p' + wall*extension'
};
struct Response {
    double pressure_rate_pa_s, extension_rate_m_s;
    double liquid_m3_s, wall_m3_s;
    double inflow_m3_s() const { return liquid_m3_s+wall_m3_s; }
};
struct Equivalent {
    Node port, wall;
    Branch dashpot;
};
struct Linearization {
    double reference_ml, bias_mmhg, fluid_ml_mmhg, wall_ml_mmhg, resistance_mmhg_s_ml;

    // Partition one reference inventory between a direct compliance and
    // a series RC leg. Only the sum of the two storage increments is
    // meaningful. The auxiliary node carries the filtered pressure.
    Equivalent elements(std::string port, std::string wall, std::string branch) const {
        if(port.empty() || wall.empty() || branch.empty() || port==wall)
            throw std::invalid_argument("invalid chamber names");
        Equivalent e{};
        e.port.name=std::move(port);
        e.wall.name=std::move(wall);
        e.port.ep=1/fluid_ml_mmhg;
        e.wall.ep=1/wall_ml_mmhg;
        e.port.pext=e.wall.pext=bias_mmhg;
        const double total=fluid_ml_mmhg+wall_ml_mmhg;
        e.port.vinit=e.port.v0=reference_ml*(fluid_ml_mmhg/total);
        e.wall.vinit=e.wall.v0=reference_ml*(wall_ml_mmhg/total);
        e.dashpot.name=std::move(branch);
        e.dashpot.from=e.port.name;
        e.dashpot.to=e.wall.name;
        e.dashpot.r=resistance_mmhg_s_ml;
        return e;
    }
};

class Chamber {
    Properties p_;
    double h_; // d²(volume)/d(diameter)²
    static void check(double v) {
        if(!std::isfinite(v)) throw std::domain_error("nonfinite hydraulic quantity");
    }
    static void positive(double v) {
        if(!(v>0 && std::isfinite(v))) throw std::domain_error("invalid hydraulic domain");
    }
    double wall_rate(State x, double k_m_pa) const {
        positive(k_m_pa);
        const double v=std::fma(k_m_pa,x.pressure_pa,-x.extension_m)/p_.relaxation_s;
        check(v);
        return v;
    }
    static Response response(double rate,double speed,double liquid,double wall) {
        for(double v:{rate,speed,liquid,wall,liquid+wall}) check(v);
        return {rate,speed,liquid,wall};
    }

public:
    explicit Chamber(Properties p) : p_(p), h_((std::acos(-1.)/2)*p.length_m) {
        for(double x:{p.diameter_m,p.length_m,p.relaxation_s,p.liquid_bulk_pa,
                      p.heat_ratio,p.atmosphere_pa})
            positive(x);
        if(!(p.air_ratio>=0 && std::isfinite(p.air_ratio) && p.heat_ratio>=1))
            throw std::domain_error("invalid gas properties");
        (void)coefficients({0.,0.});
    }

    const Properties& properties() const { return p_; }
    double curvature_m() const { return h_; }

    Coefficients coefficients(State x) const {
        const double d=p_.diameter_m+x.extension_m;
        const double p=p_.atmosphere_pa+x.pressure_pa;
        positive(d);
        positive(p);
        const double area=h_*d, volume=.5*area*d;
        const double inv=1/p_.liquid_bulk_pa;
        double beta=inv, derivative=0;
        if(p_.air_ratio>0) {
            const double gas=p_.air_ratio*std::pow(p_.atmosphere_pa/p,1/p_.heat_ratio);
            positive(gas);
            const double fraction=gas/(1+gas), u=(1/p_.heat_ratio)/p;
            beta=inv/(1+gas)+fraction*u;
            derivative=-fraction*u*((u-inv)/(1+gas)+1/p);
        }
        const double correction=1+x.pressure_pa*beta;
        const double fluid=volume*beta, wall=area*correction;
        // Require positive absolute pressure, a positive lumen and a
        // positive incremental wall contribution. No cavitation model.
        for(double z:{area,volume,beta,fluid,wall}) positive(z);
        check(derivative);
        return {volume,area,beta,derivative,fluid,wall};
    }

    Response at_pressure_rate(State x,double k_m_pa,double rate_pa_s) const {
        const auto c=coefficients(x);
        const double speed=wall_rate(x,k_m_pa);
        return response(rate_pa_s,speed,c.fluid_m3_pa*rate_pa_s,c.wall_m2*speed);
    }

    Response at_flow(State x,double k_m_pa,double q_m3_s) const {
        const auto c=coefficients(x);
        const double speed=wall_rate(x,k_m_pa);
        const double wall=c.wall_m2*speed;
        const double liquid=q_m3_s-wall;
        return response(liquid/c.fluid_m3_pa,speed,liquid,wall);
    }

    Linearization linearize(double bias_pa,double k_m_pa) const {
        positive(k_m_pa);
        const auto c=coefficients({bias_pa,k_m_pa*bias_pa});
        constexpr double conversion=133.322*1e6;
        const double fluid=c.fluid_m3_pa*conversion, wall=c.wall_m2*k_m_pa*conversion;
        const double resistance=p_.relaxation_s/wall;
        for(double a:{1/fluid,1/wall,fluid+wall,1e6*c.volume_m3,resistance}) positive(a);
        return {c.volume_m3*1e6,bias_pa/133.322,fluid,wall,resistance};
    }
};

} // namespace eon::cardio::experimental::hydraulic
