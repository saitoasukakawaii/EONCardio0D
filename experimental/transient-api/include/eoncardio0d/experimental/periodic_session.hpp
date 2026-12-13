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
    bool feedback_checked=false,feedback_history_match=false,events_match=false;
    double feedback_scaled_error=0.;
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
    
// Fixed-rate sampled-feedback periodic orbit. Require an integer number
// of controller ticks per nominal cycle and include every tick on the
// output phase grid. There is no implicit resampling of delayed commands.
inline PeriodicResult run_periodic(HybridFeedbackSession& s,const PeriodicControls& c,const Sink& sink){
    const double nominal=s.period_s(),dt=s.control_interval_s(),ratio=nominal/dt;
    if(s.variable_rate()||!sink||!implicit_detail::finite({nominal,dt,ratio,c.relative,c.absolute})||
       !(nominal>0&&dt>0&&ratio>=1&&ratio<=4096&&c.relative>0&&c.relative<1&&c.absolute>0)||
       c.samples_per_cycle<2||c.samples_per_cycle>4096||c.max_cycles<2||c.min_cycles<2||
       c.min_cycles>c.max_cycles||!c.stable_cycles||c.stable_cycles>=c.max_cycles||
       static_cast<std::size_t>(c.samples_per_cycle)*c.max_cycles>250000||s.sample().time_s!=0)
        throw std::invalid_argument("Invalid fixed-HR feedback periodic request");
    const auto ticks=static_cast<unsigned>(std::llround(ratio));
    const double T=static_cast<double>(ticks)*dt;
    if(std::abs(nominal-T)>2e-12||T*c.max_cycles>120||c.samples_per_cycle%ticks)
        throw std::invalid_argument("Periodic phase grid must include every commensurate controller tick");
    const unsigned stride=c.samples_per_cycle/ticks;
    std::vector<std::size_t> physical,integrals;
    for(std::size_t i=0;i<s.channels().size();++i){
        const auto& n=s.channels()[i].name;
        if(n.rfind("I_",0)==0||n=="external_net_ml")integrals.push_back(i);
        else if(n!="balance_residual_ml"&&n!="control_tick_count"&&n!="beat_count"&&
                n!="cardiac_phase"&&n.rfind("integration_",0)!=0)physical.push_back(i);
    }
    using History=HybridFeedbackNetwork::PeriodicHistory;
    struct Frame {Snapshot wave;History history;std::vector<int> modes;};
    std::size_t cells=0;
    const auto capture=[&](){
        Frame x{s.sample(),s.periodic_history(),s.mode_signature()};
        if(x.wave.values.size()!=s.channels().size()||
           !implicit_detail::finite(x.wave.values)||!implicit_detail::finite(x.history.times)||
           !implicit_detail::finite(x.history.values))throw SolveFailure("Nonfinite periodic feedback snapshot");
        cells+=x.wave.values.size()+x.history.times.size()+x.history.values.size()+x.modes.size()+x.history.queue_sizes.size();
        if(cells>2000000)throw std::invalid_argument("Periodic feedback history exceeds phase-grid memory budget");
        return x;
    };
    const auto scaled=[&](double a,double b){
        const double e=std::abs(a-b)/(c.absolute+c.relative*std::max(std::abs(a),std::abs(b)));
        if(!std::isfinite(e))throw SolveFailure("Nonfinite periodic feedback defect");
        return e;
    };
    auto start=capture();sink(start.wave);
    std::vector<Frame> previous;
    std::vector<Event> prev_events;
    PeriodicResult result;result.feedback_checked=true;
    const double time_tol=2e-10*std::max(1.,T);
    const double event_tol=c.absolute+c.relative*T;
    for(unsigned beat=1;beat<=c.max_cycles;++beat){
        cells=0;std::vector<Frame> current{start};
        const double origin=start.wave.time_s;
        const auto event_begin=s.events().size();
        for(unsigned k=1;k<=c.samples_per_cycle;++k){
            const auto sample_index=static_cast<std::size_t>(beat-1)*c.samples_per_cycle+k;
            const double t=sample_index%stride==0?
                static_cast<double>(sample_index/stride)*dt:
                (static_cast<double>(sample_index)/stride)*dt;
            s.advance(t);
            if(s.controller_ticks()!=sample_index/stride)throw SolveFailure("Periodic controller cadence mismatch");
            auto frame=capture();sink(frame.wave);current.push_back(std::move(frame));
        }
        std::vector<Event> events;
        for(std::size_t i=event_begin;i<s.events().size();++i){
            auto e=s.events()[i];e.time_s-=origin;events.push_back(std::move(e));
        }
        const auto st=s.statistics();
        if(!std::isfinite(st.max_balance_error_ml)||st.max_balance_error_ml>1e-7)
            throw SolveFailure("Periodic feedback conservation audit");
        result.cycles=beat;
        if(!previous.empty()){
            double error=0.,history_error=0.;
            bool modes=true,history=true,event_match=events.size()==prev_events.size();
            for(std::size_t i=0;i<current.size();++i){
                const auto& a=current[i];const auto& b=previous[i];
                modes=modes&&a.modes==b.modes;
                for(auto j:physical)error=std::max(error,scaled(a.wave.values[j],b.wave.values[j]));
                for(auto j:integrals)error=std::max(error,scaled(
                    a.wave.values[j]-current.front().wave.values[j],
                    b.wave.values[j]-previous.front().wave.values[j]));
                if(a.history.queue_sizes!=b.history.queue_sizes||
                   a.history.times.size()!=b.history.times.size()||
                   a.history.values.size()!=b.history.values.size()){history=false;continue;}
                for(std::size_t j=0;j<a.history.times.size();++j)
                    if(std::abs(a.history.times[j]-b.history.times[j])>time_tol)history=false;
                for(std::size_t j=0;j<a.history.values.size();++j)
                    history_error=std::max(history_error,scaled(a.history.values[j],b.history.values[j]));
            }
            if(event_match)for(std::size_t i=0;i<events.size();++i){
                const auto& a=events[i];const auto& b=prev_events[i];
                if(a.subject!=b.subject||a.kind!=b.kind||std::abs(a.time_s-b.time_s)>event_tol)
                    event_match=false;
            }
            // Do not certify a seemingly stationary prehistory before
            // the delay line has seen a full live cycle on both sides.
            const bool warm=previous.front().wave.time_s+time_tol>=s.feedback_history_warmup_s();
            result.scaled_error=std::max(error,history_error);
            result.feedback_scaled_error=history_error;
            result.feedback_history_match=history&&warm&&history_error<=1.;
            result.modes_match=modes;result.events_match=event_match;
            const bool pass=result.scaled_error<=1.&&result.feedback_history_match&&modes&&event_match;
            result.stable_cycles=pass?result.stable_cycles+1:0;
            if(beat>=c.min_cycles&&result.stable_cycles>=c.stable_cycles){result.converged=true;return result;}
        }
        start=current.back();previous=std::move(current);prev_events=std::move(events);
    }
    return result;
}
}
