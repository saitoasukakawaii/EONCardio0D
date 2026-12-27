#pragma once
#include <eoncardio0d/experimental/hybrid_feedback.hpp>

namespace eon::cardio::experimental {
namespace hybrid_checkpoint_detail {
inline void prepare(std::ios& s){s.imbue(std::locale::classic());}
inline void precision(std::ostream& s){prepare(s);s<<std::setprecision(std::numeric_limits<double>::max_digits10);}
template<class... T>void write(std::ostream& s,const T&... v){((s<<v<<' '),...);}
template<class... T>void read(std::istream& s,T&&... v){
    if(!(s>>...>>v))throw std::invalid_argument("Truncated Hybrid checkpoint");
}
inline void end(std::istream& s){s>>std::ws;if(!s.eof())throw std::invalid_argument("Trailing Hybrid checkpoint data");}
inline void finite(const Vector& v){if(!implicit_detail::finite(v))throw std::invalid_argument("Nonfinite checkpoint state");}
inline void vector(std::ostream& s,const Vector& v){write(s,v.size());for(double x:v)write(s,x);}
inline void vector(std::istream& s,Vector& v){
    std::size_t n=0;read(s,n);if(n!=v.size())throw std::invalid_argument("Checkpoint vector size mismatch");
    for(auto& x:v)read(s,x);
    finite(v);
}
inline std::uint64_t checksum(const std::string& s){
    // FNV-1a detects accidental payload corruption, not hostile modification.
    std::uint64_t h=14695981039346656037ull;
    for(char c:s){h^=static_cast<unsigned char>(c);h*=1099511628211ull;}return h;
}
inline constexpr std::size_t max_bytes=64u*1024u*1024u;
}
inline std::string HybridFeedbackNetwork::configuration_identity()const{
    using hybrid_checkpoint_detail::write;
    std::ostringstream s;hybrid_checkpoint_detail::precision(s);
    // Exact ordered original configuration, including fields that currently
    // do not affect Hybrid. Never use topology alone as restart identity.
    write(s,std::quoted(cfg_.title),cfg_.hr,cfg_.steps_per_cycle,cfg_.max_cycles,cfg_.tol,
        cfg_.rk4,cfg_.min_cycles,cfg_.relative_l2,cfg_.bounded_leaflet,cfg_.stable_cycles);
    write(s,cfg_.nodes.size());
    for(const auto& n:cfg_.nodes)write(s,std::quoted(n.name),static_cast<int>(n.activation),
        n.ep,n.ea,n.vinit,n.v0,n.pext,n.s,n.slope,n.start,n.rise,n.fall,
        n.tau1,n.tau2,n.m1,n.m2,n.ks,n.kappa,n.mu_av,n.beta,n.pactive,n.qsource);
    write(s,cfg_.branches.size());
    for(const auto& b:cfg_.branches){
        write(s,std::quoted(b.name),std::quoted(b.from),std::quoted(b.to),b.r,b.l,b.k,b.qinit,b.valve,
            b.cq,b.kp,b.kf,b.kb,b.kv,b.stop,b.reference,b.min_angle,bool(b.dynamic_valve),bool(b.bed));
        if(b.dynamic_valve){const auto& v=*b.dynamic_valve;write(s,v.amax,v.amin,v.length,v.kvo,v.kvc,v.rho,v.zeta0);}
        if(b.bed){const auto& v=*b.bed;write(s,v.r0,v.ptm0,v.pzf,v.pext);}
    }
    write(s,cfg_.diaphragms.size());
    for(const auto& d:cfg_.diaphragms)write(s,std::quoted(d.name),std::quoted(d.atrium),std::quoted(d.ventricle),
        d.mass,d.area,d.ke,d.kf,d.ksta,d.kstv);
    write(s,cfg_.hearts.size());
    for(const auto& h:cfg_.hearts)write(s,std::quoted(h.name),std::quoted(h.la),std::quoted(h.lv),
        std::quoted(h.ra),std::quoted(h.rv),h.kpc,h.vpc0,h.phi,h.vextra);
    write(s,cfg_.coronary.size());
    for(const auto& d:cfg_.coronary){
        write(s,std::quoted(d.name),std::quoted(d.from),std::quoted(d.to),
            std::quoted(d.heart),std::quoted(d.wall),d.depth,d.alpha,d.c1,d.c2,d.v1,d.v2,d.ptm1,d.ptm2,d.r1,d.rm,d.r2);
        // Preserve the original identity for volume-dependent layers.
        if(d.fixed_resistance)write(s,"fixed-resistance");
    }
    write(s,c_.control_dt,c_.max_dt,c_.root_tol,c_.attempt_budget,c_.newton.scaled_residual_tolerance,
        c_.newton.difference_relative_step,c_.newton.max_iterations,c_.newton.max_backtracks,
        c_.adaptive,c_.min_dt,c_.relative,c_.absolute_factor);
    write(s,feedback_.size());
    for(const auto& f:feedback_){const auto& b=f.b;
        write(s,std::quoted(b.name),std::quoted(b.sensor),std::quoted(b.target),static_cast<int>(b.kind),
            b.setpoint,b.filter_tau,b.gain,b.tau,b.delay,b.lower,b.upper);
    }
    return s.str();
}
inline std::string HybridFeedbackNetwork::checkpoint()const{
    using namespace hybrid_checkpoint_detail;
    std::ostringstream s;precision(s);
    write(s,std::quoted(identity_),initial_,tick_,beat_,hr_,clock_time_,phase_anchor_);
    const auto& v=state_.value;write(s,v.time_s,v.scaled_residual,v.iterations,v.order);
    vector(s,v.x);vector(s,v.xdot);vector(s,transport_);
    write(s,state_.modes.size());for(auto m:state_.modes)write(s,static_cast<int>(m));
    // Boundary pressures and controlled parameters are the only mutable
    // configuration coefficients. Reapply absolute effector values on load.
    for(const auto& n:cfg_.nodes)if(n.activation==Activation::pressure)write(s,n.pext);
    write(s,feedback_.size());
    for(const auto& b:feedback_){
        write(s,b.filtered,b.observed,b.command,b.applied);
        const auto f=b.filter.snapshot();write(s,f.time,f.value,f.target,f.pending.size());
        for(const auto& p:f.pending)write(s,p.first,p.second);
    }
    const auto& a=stats_;
    write(s,a.ticks,a.steps,a.events,a.mass_error,a.local_error,a.remap_error,a.latch_count,
        a.max_latch_pressure_jump,a.zero_area_remaps,a.max_zero_area_history_error,a.attempts,a.rejected,
        a.be,a.bdf2,a.restarts,a.zero_area_be,a.max_accepted_estimate);
    write(s,events_.size());
    for(const auto& e:events_)write(s,std::quoted(e.branch),std::quoted(e.kind),e.t,e.lo,e.hi,e.before,e.after);
    const auto payload=s.str();if(payload.size()>max_bytes)throw std::runtime_error("Hybrid checkpoint too large");
    std::ostringstream out;precision(out);
    write(out,"EONHYBRID",1,checksum(payload),std::quoted(payload));
    auto result=out.str();if(result.size()>max_bytes)throw std::runtime_error("Hybrid checkpoint too large");
    return result;
}
inline void HybridFeedbackNetwork::restore_checkpoint(const std::string& record){
    using namespace hybrid_checkpoint_detail;
    if(record.size()>max_bytes)throw std::invalid_argument("Hybrid checkpoint too large");
    std::istringstream envelope(record);prepare(envelope);
    std::string magic,payload;unsigned version=0;std::uint64_t hash=0;
    read(envelope,magic,version,hash,std::quoted(payload));end(envelope);
    if(magic!="EONHYBRID"||version!=1||checksum(payload)!=hash)
        throw std::invalid_argument("Invalid Hybrid checkpoint version/checksum");
    auto n=clone();std::istringstream s(payload);prepare(s);
    std::string identity;double initial=0.;
    read(s,std::quoted(identity),initial,n->tick_,n->beat_,n->hr_,n->clock_time_,n->phase_anchor_);
    if(identity!=identity_||initial!=initial_)throw std::invalid_argument("Hybrid checkpoint configuration mismatch");
    auto& v=n->state_.value;read(s,v.time_s,v.scaled_residual,v.iterations,v.order);
    vector(s,v.x);vector(s,v.xdot);vector(s,n->transport_);
    finite({v.time_s,v.scaled_residual,n->hr_,n->clock_time_,n->phase_anchor_});
    if(v.time_s<0||v.time_s>120||v.scaled_residual<0||v.order>2||
       n->hr_<=0||n->clock_time_<0||n->clock_time_>v.time_s+eps||
       n->phase_anchor_<0||n->phase_anchor_>1||n->tick_==0||n->beat_==0)
        throw std::invalid_argument("Invalid Hybrid checkpoint clock/state");
    std::size_t count=0;read(s,count);
    if(count!=n->state_.modes.size())throw std::invalid_argument("Checkpoint mode size mismatch");
    for(auto& m:n->state_.modes){int mode=0;read(s,mode);
        if(mode<0||mode>2)throw std::invalid_argument("Invalid checkpoint contact mode");
        m=static_cast<HybridNetwork::Mode>(mode);
    }
    auto next=n->cfg_;
    for(auto& node:next.nodes)if(node.activation==Activation::pressure){read(s,node.pext);finite({node.pext});}
    read(s,count);if(count!=n->feedback_.size())throw std::invalid_argument("Checkpoint binding count");
    double expected_hr=next.hr;
    for(auto& b:n->feedback_){
        read(s,b.filtered,b.observed,b.command,b.applied);finite({b.filtered,b.observed,b.command,b.applied});
        DelayedFirstOrder::Snapshot f{};read(s,f.time,f.value,f.target,count);
        if(count>c_.attempt_budget||count>max_bytes/sizeof(std::pair<double,double>)||count>=n->tick_)
            throw std::invalid_argument("Checkpoint delay queue too large");
        f.pending.resize(count);
        for(auto& p:f.pending)read(s,p.first,p.second);
        if(f.time!=static_cast<double>(n->tick_-1)*c_.control_dt||f.value!=b.command||
           b.applied<b.b.lower||b.applied>b.b.upper||
           (b.b.kind!=HybridEffector::elastance_scale&&b.applied!=b.command))
            throw std::invalid_argument("Checkpoint feedback clock/value mismatch");
        b.filter.restore(f);
        apply(next,b);if(b.b.kind==HybridEffector::heart_rate)expected_hr=b.applied;
    }
    if(expected_hr!=n->hr_)throw std::invalid_argument("Checkpoint HR mismatch");
    auto& a=n->stats_;
    read(s,a.ticks,a.steps,a.events,a.mass_error,a.local_error,a.remap_error,a.latch_count,
        a.max_latch_pressure_jump,a.zero_area_remaps,a.max_zero_area_history_error,a.attempts,a.rejected,
        a.be,a.bdf2,a.restarts,a.zero_area_be,a.max_accepted_estimate);
    finite({a.mass_error,a.local_error,a.remap_error,a.max_latch_pressure_jump,a.max_zero_area_history_error,a.max_accepted_estimate});
    if(a.steps>c_.attempt_budget||a.attempts>c_.attempt_budget||a.ticks>a.steps||a.rejected>a.attempts||
       a.be>a.steps||a.bdf2!=a.steps-a.be||a.zero_area_be>a.be||n->tick_-1!=a.ticks||
       n->beat_-1!=a.latch_count||a.mass_error<0||a.mass_error>1e-7||a.local_error<0||a.local_error>1e-7||
       a.remap_error!=0||a.max_zero_area_history_error!=0||
       a.max_latch_pressure_jump<0||a.max_latch_pressure_jump>1e-7||
       a.max_accepted_estimate<0||a.max_accepted_estimate>1.)
        throw std::invalid_argument("Checkpoint integration counters/audits");
    if(static_cast<double>(a.ticks)*c_.control_dt>v.time_s+eps||
       static_cast<double>(n->tick_)*c_.control_dt<v.time_s-eps)
        throw std::invalid_argument("Checkpoint controller schedule");
    read(s,count);if(count!=a.events||count>max_bytes/sizeof(HybridNetwork::Event))
        throw std::invalid_argument("Checkpoint event count");
    n->events_.clear();n->events_.reserve(count);double previous=0.;
    for(std::size_t i=0;i<count;++i){
        HybridNetwork::Event e{};read(s,std::quoted(e.branch),std::quoted(e.kind),e.t,e.lo,e.hi,e.before,e.after);
        finite({e.t,e.lo,e.hi,e.before,e.after});
        if(e.branch.empty()||e.kind.empty()||e.t<previous-eps||e.t>v.time_s+eps||
           e.lo>e.t||e.hi<e.t||e.lo<0)
            throw std::invalid_argument("Checkpoint event history");
        previous=e.t;n->events_.push_back(std::move(e));
    }
    end(s);
    // Rebuild only constitutive functions from the exact saved parameters.
    // Never call initial() or a zero-duration solve: accepted x/xdot and
    // endpoint valve history must survive bit-for-bit on this build.
    n->cfg_=std::move(next);n->net_=std::make_unique<HybridNetwork>(n->cfg_);n->install_clock(*n->net_);
    implicit_detail::state_dimensions(n->net_->model_,v);
    if(std::abs(n->net_->invariant(n->state_)-initial_)>1e-7)
        throw std::invalid_argument("Checkpoint inventory ledger");
    for(const auto& node:n->cfg_.nodes)if(node.activation!=Activation::pressure&&node.activation!=Activation::junction)
        if(v.x[n->net_->dof("V_"+node.name)]<0)throw std::invalid_argument("Checkpoint negative storage");
    for(const auto& m:n->net_->mynard_)if(v.x[m.z]< -1e-12||v.x[m.z]>1.+1e-12||
        (m.e.dynamic_valve->amin==0&&v.x[m.z]<=0&&std::abs(v.x[m.q])>1e-10))
        throw std::invalid_argument("Checkpoint valve history");
    for(std::size_t i=0;i<n->net_->leaves_.size();++i){
        const auto& l=n->net_->leaves_[i];const auto mode=n->state_.modes[i];
        if(v.x[l.theta]<l.e.min_angle-1e-8||v.x[l.theta]>l.e.stop+1e-8||
           (mode!=HybridNetwork::Mode::free&&std::abs(v.x[l.w])>1e-7))
            throw std::invalid_argument("Checkpoint leaflet state");
    }
    if(n->has_rate_)(void)n->active_phase(v.time_s);
    *this=std::move(*n);
}
} // namespace eon::cardio::experimental
