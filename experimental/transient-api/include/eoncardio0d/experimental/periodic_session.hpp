#pragma once
#include <eoncardio0d/experimental/transient_session.hpp>

namespace eon::cardio::experimental::transient {

// Same physical session as transient advancement. The sampled waveform and
// discrete active-set signature must match phase-to-phase. Cumulative
// transport is compared by per-cycle increments rather than absolute value.
// Only the fixed-HR Hybrid backend is admitted; feedback delay queues and
// nonperiodic forcing must not be silently ignored by a convergence test.
struct PeriodicControls {
    unsigned samples_per_cycle=128,max_cycles=80,min_cycles=2,stable_cycles=2;
    double relative=1e-4,absolute=1e-7;
};
struct PeriodicResult {
    bool converged=false;
    unsigned cycles=0,stable_cycles=0;
    double scaled_error=0;
    bool modes_match=false;
};
inline PeriodicResult run_periodic(HybridSession& s,const PeriodicControls& c,const Sink& sink){
    const double T=s.period_s();
    if(!sink||!std::isfinite(T)||T<=0||c.samples_per_cycle<2||c.samples_per_cycle>4096||
       c.max_cycles<2||c.min_cycles<2||c.min_cycles>c.max_cycles||
       !c.stable_cycles||c.stable_cycles>=c.max_cycles||
       static_cast<std::size_t>(c.samples_per_cycle)*c.max_cycles>250000||
       T*c.max_cycles>120||!implicit_detail::finite({c.relative,c.absolute})||
       !(c.relative>0&&c.relative<1&&c.absolute>0)||s.sample().time_s!=0)
        throw std::invalid_argument("Invalid periodic controls or session");
    std::vector<std::size_t> physical,integral;
    for(std::size_t i=0;i<s.channels().size();++i){
        const auto& n=s.channels()[i].name;
        if(n.rfind("I_",0)==0||n=="external_net_ml")integral.push_back(i);
        else if(n!="balance_residual_ml"&&n!="inventory_ml")physical.push_back(i);
    }
    if(physical.empty())throw std::invalid_argument("No periodic physical channels");
    const auto capture=[&](){
        auto x=s.sample();
        if(x.values.size()!=s.channels().size()||!std::isfinite(x.time_s)||!implicit_detail::finite(x.values))
            throw SolveFailure("Invalid periodic snapshot");
        return x;
    };
    // Include phase zero on both sides of each comparison (once in CSV).
    auto start=capture();sink(start);
    std::vector<Snapshot> previous;
    std::vector<std::vector<int>> prev_modes;
    PeriodicResult result;
    for(unsigned beat=1;beat<=c.max_cycles;++beat){
        std::vector<Snapshot> current{start};
        std::vector<std::vector<int>> modes{s.mode_signature()};
        for(unsigned k=1;k<=c.samples_per_cycle;++k){
            const double t=T*(static_cast<double>(beat-1)+static_cast<double>(k)/c.samples_per_cycle);
            s.advance(t);auto x=capture();sink(x);current.push_back(std::move(x));
            modes.push_back(s.mode_signature());
        }
        const auto st=s.statistics();
        if(!std::isfinite(st.max_balance_error_ml)||st.max_balance_error_ml>1e-7)
            throw SolveFailure("Periodic conservation audit");
        result.cycles=beat;
        if(!previous.empty()){
            double error=0;
            for(auto j:physical){
                double peak=0.,diff=0.;
                for(std::size_t i=0;i<current.size();++i){
                    peak=std::max({peak,std::abs(current[i].values[j]),std::abs(previous[i].values[j])});
                    diff=std::max(diff,std::abs(current[i].values[j]-previous[i].values[j]));
                }
                error=std::max(error,diff/(c.absolute+c.relative*peak));
            }
            // Compare signed cumulative transport curves relative to
            // their own phase-zero value, including the external ledger.
            for(auto j:integral){
                double peak=0.,diff=0.;
                for(std::size_t i=0;i<current.size();++i){
                    const double a=current[i].values[j]-current.front().values[j];
                    const double b=previous[i].values[j]-previous.front().values[j];
                    peak=std::max({peak,std::abs(a),std::abs(b)});diff=std::max(diff,std::abs(a-b));
                }
                error=std::max(error,diff/(c.absolute+c.relative*peak));
            }
            result.scaled_error=error;
            result.modes_match=modes==prev_modes;
            result.stable_cycles=(error<=1&&result.modes_match)?result.stable_cycles+1:0;
            if(beat>=c.min_cycles&&result.stable_cycles>=c.stable_cycles){result.converged=true;return result;}
        }
        start=current.back();previous=std::move(current);prev_modes=std::move(modes);
    }
    // A bounded completion is not a converged periodic solution.
    return result;
}
}
