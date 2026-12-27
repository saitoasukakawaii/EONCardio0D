#pragma once
#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/experimental/residual_network.hpp>
#include <cmath>
#include <stdexcept>
#include <string>
#include <vector>

namespace eon::cardio::experimental {

// Explicit compatibility boundary for the expanded legacy Config. Unsupported
// laws are errors; never silently approximate or drop a physical component.
// Fixed HR only. Existing RK4 and backward Euler implementations are unchanged.
inline std::string canonical_branch(const std::string& name) {
    return name.rfind("Q_",0)==0?name.substr(2):name;
}

inline TimeFunction activation_function(const Node& n,double hr) {
    static constexpr double pi=3.14159265358979323846;
    const double T=60/hr;
    if(!std::isfinite(T)||T<=0) throw std::invalid_argument("Invalid fixed heart rate");
    if(n.activation==Activation::passive) return constant(0);
    if(n.activation==Activation::cosine) {
        if(!implicit_detail::finite({n.start,n.rise,n.fall})||
           n.start<0||n.start>=T||n.rise<=0||n.fall<=0||n.rise+n.fall>T)
            throw std::invalid_argument("Invalid cosine activation: "+n.name);
        return [n,T](double t) {
            const double x=std::fmod(t,T);
            const double a=x<n.start?x+(T-n.start):x-n.start;
            if(a<n.rise) return .5*(1-std::cos(pi*a/n.rise));
            if(a<n.rise+n.fall) return .5*(1+std::cos(pi*(a-n.rise)/n.fall));
            return 0.;
        };
    }
    if(n.activation==Activation::atrium||n.activation==Activation::ventricle) {
        const double tv=.714*(-.33*T*T+.69*T+.029),ta=.6*tv;
        const double tau=(30.2*std::exp(-hr/81.2)+31.4)*.001;
        if(!(tv>0&&tv<T&&2*ta<T&&ta+.05<T))
            throw std::invalid_argument("Invalid Liang activation at this HR: "+n.name);
        return [n,T,tv,ta,tau](double t) {
            const double x=std::fmod(t,T);
            if(n.activation==Activation::atrium) {
                double a=x-(T-ta-.05);if(a<0)a+=T;
                return a<2*ta?.5*(1-std::cos(pi*a/ta)):0.;
            }
            if(x<=tv) {
                const double a=pi*x/tv;
                return .5*(1-std::cos(a))+std::exp(-(T-tv)/tau)*std::cos(a/2);
            }
            return std::exp(-(x-tv)/tau);
        };
    }
    if(n.activation==Activation::two_hill) {
        if(!implicit_detail::finite({n.start,n.tau1,n.tau2,n.m1,n.m2})||
           n.start<0||n.start>=T||n.tau1<=0||n.tau2<=0||n.m1<=0||n.m2<=0)
            throw std::invalid_argument("Invalid double Hill activation: "+n.name);
        const auto hill=[n](double x) {
            if(x<=0)return 0.;
            return 1/(1+std::pow(n.tau1/x,n.m1))/(1+std::pow(x/n.tau2,n.m2));
        };
        double lo=0,hi=T;
        for(int i=0;i<70;++i) {
            const double t=(lo+hi)/2;
            if(n.m1/(1+std::pow(t/n.tau1,n.m1))>n.m2/(1+std::pow(n.tau2/t,n.m2)))lo=t;
            else hi=t;
        }
        const double peak=hill(hi);
        if(!(std::isfinite(peak)&&peak>0)) throw std::invalid_argument("Invalid Hill peak");
        return [n,T,peak,hill](double t) {
            double age=std::fmod(t-n.start,T);
            if(age<0)age+=T;
            if(T-age<=1e-12*T||age<=1e-12*T)age=0;
            return hill(age)/peak;
        };
    }
    throw std::invalid_argument("Unsupported activation: "+n.name);
}

inline ResidualNetwork from_config(const Config& cfg) {
    if(!std::isfinite(cfg.hr)||cfg.hr<=0)throw std::invalid_argument("Invalid HR");
    // This adapter maps scalar sources to constant functors. Never discard
    // a time-dependent drive or substitute a linear law for a cuff wall.
    if(cfg.rk4_substeps!=1)
        throw std::invalid_argument("DAE adapter does not support RK4 substeps");
    if(!cfg.boundaries.empty()||cfg.cuff_protocol||cfg.time_course)
        throw std::invalid_argument("DAE adapter does not support periodic boundaries, time courses or cuff protocols");
    if(!cfg.hearts.empty()||!cfg.diaphragms.empty()||!cfg.coronary.empty())
        throw std::invalid_argument("DAE adapter does not support coupled Mynard heart, diaphragm or coronary layers");
    std::vector<ResidualNode> nodes;
    std::vector<ResidualBranch> branches;
    for(const auto& n:cfg.nodes) {
        if(n.cuff_wall||n.pressure_law||n.allow_negative_tangent||
           !implicit_detail::finite({n.ep,n.ea,n.vinit,n.v0,n.pext,n.s,n.slope,n.beta,n.pactive,
                                     n.qsource,n.ks,n.kappa,n.mu_av})||
           n.ep<0||n.ea<0||n.s<0||n.slope<0||n.beta<0||n.pactive<0||
           n.ks!=0||n.kappa!=0||n.mu_av!=0)
            throw std::invalid_argument("Invalid or unsupported node parameters: "+n.name);
        ResidualNode z;
        z.name=n.name;z.initial_volume=n.vinit;z.unstressed_volume=n.v0;
        z.external_pressure=constant(n.pext);z.supply=constant(n.qsource);
        z.beta=n.beta;z.viscosity=n.s;z.pressure_viscosity=n.slope;
        if(n.activation==Activation::pressure||n.activation==Activation::junction) {
            if(n.ep!=0||n.ea!=0||n.pactive!=0||
               (n.activation==Activation::pressure&&n.qsource!=0)||
               (n.activation==Activation::junction&&n.pext!=0))
                throw std::invalid_argument("Invalid prescribed pressure/junction: "+n.name);
            z.kind=n.activation==Activation::pressure?NodeKind::pressure:NodeKind::junction;
        } else {
            if(n.ep<=0||n.qsource!=0||
               (n.activation==Activation::passive&&n.ea!=0)||
               (n.beta>0&&n.activation!=Activation::passive)||
               (n.pactive>0&&(n.activation!=Activation::cosine||n.ea<=0||n.s!=0||n.slope!=0)))
                throw std::invalid_argument("Invalid storage/source combination: "+n.name);
            const auto a=activation_function(n,cfg.hr);
            z.elastance=[n,a](double t){return n.ep+n.ea*a(t);};
            if(n.pactive>0)z.external_pressure=[n,a](double t){return n.pext+n.pactive*a(t);};
        }
        nodes.push_back(std::move(z));
    }
    for(const auto& b:cfg.branches) {
        if(b.stage_only_contact||b.cuff_resistor||b.dynamic_valve||b.bed||b.cq!=0||b.kp!=0||b.kf!=0||b.kb!=0||b.kv!=0||
           b.min_angle!=0||b.stop!=0||b.reference!=0|| (b.valve&&b.l>0))
            throw std::invalid_argument("Unsupported DAE branch (orifice, dynamic valve, bed, or inertial diode): "+b.name);
        ResidualBranch z;z.name=canonical_branch(b.name);z.from=b.from;z.to=b.to;
        z.r=b.r;z.l=b.l;z.k=b.k;z.initial_flow=b.qinit;z.diode=b.valve;
        branches.push_back(std::move(z));
    }
    return ResidualNetwork(std::move(nodes),std::move(branches));
}

enum class Scheme { backward_euler,bdf2 };
struct IntegrationStats {
    double initial_inventory_ml=0,max_volume_residual_ml=0,max_scaled_residual=0;
    double min_accepted_dt_s=std::numeric_limits<double>::infinity();
    std::size_t accepted_steps=0,recovered_intervals=0,be_steps=0,bdf2_steps=0;
    std::size_t newton_iterations=0;
};

using SampleSink=std::function<void(const ImplicitState&)>;
inline IntegrationStats integrate_config(const Config& cfg,double duration,std::size_t steps,
        Scheme scheme,const SampleSink& sink,unsigned max_halvings=8,const NewtonOptions& options={}) {
    if(!std::isfinite(duration)||duration<=0||steps==0||!sink||
       steps>2000000) throw std::invalid_argument("Invalid explicit transient interval");
    const auto net=from_config(cfg);const auto system=net.system();
    auto previous=net.initial(0,options),older=previous;
    IntegrationStats stats;stats.initial_inventory_ml=net.inventory(previous);
    const auto audit=[&](const ImplicitState& state) {
        const double error=std::abs(net.inventory(state)-stats.initial_inventory_ml-net.external_volume(state));
        if(!std::isfinite(error))throw SolveFailure("Nonfinite volume ledger");
        stats.max_volume_residual_ml=std::max(stats.max_volume_residual_ml,error);
        stats.max_scaled_residual=std::max(stats.max_scaled_residual,state.scaled_residual);
        for(const auto& n:cfg.nodes) if(n.slope!=0) {
            const double visc=n.s+n.slope*state.x.at(net.dof("P_"+n.name));
            if(visc< -1e-12)throw SolveFailure("Negative effective viscosity: "+n.name);
        }
    };
    audit(previous);sink(previous);
    for(std::size_t i=1;i<=steps;++i) {
        const double t=duration*(static_cast<double>(i)/static_cast<double>(steps));
        auto accepted=advance_with_retry(system,t,previous,
            scheme==Scheme::bdf2&&i>1?&older:nullptr,max_halvings,options);
        if(accepted.size()>1)++stats.recovered_intervals;
        for(auto& next:accepted) {
            audit(next);
            const double h=next.time_s-previous.time_s;
            stats.min_accepted_dt_s=std::min(stats.min_accepted_dt_s,h);
            ++stats.accepted_steps;
            if(next.order==1)++stats.be_steps;
            else if(next.order==2)++stats.bdf2_steps;
            stats.newton_iterations+=next.iterations;
            older=std::move(previous);previous=std::move(next);
        }
        sink(previous); // requested grid only, no interpolation or phase shifts
    }
    return stats;
}
} // namespace eon::cardio::experimental
