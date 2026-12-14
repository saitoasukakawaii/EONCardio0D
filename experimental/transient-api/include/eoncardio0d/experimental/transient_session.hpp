#pragma once
#include <eoncardio0d/experimental/hybrid_time.hpp>
#include <eoncardio0d/experimental/event_volume.hpp>
#include <eoncardio0d/experimental/bound_feedback.hpp>
#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <memory>
#include <set>
#include <functional>
#include <cstdint>

namespace eon::cardio::experimental::transient {
namespace cv=cvsim21;
namespace bf=bound_feedback;
struct Channel {std::string name,unit;};
struct NodeInfo {std::string name,kind;};
struct BranchInfo {std::string name,from,to;};
struct Event {double time_s;std::string subject,kind;};
struct Snapshot {double time_s;Vector values;};
struct Statistics {
    double initial_inventory_ml=0,inventory_ml=0,external_net_ml=0,max_balance_error_ml=0;
    std::size_t accepted=0,rejected=0,events=0;
};
class Session {
    bool faulted_=false;
protected:
    void require_usable()const{
        if(faulted_)throw std::logic_error("Session faulted after failed advancement; discard it");
    }
    void mark_faulted()noexcept{faulted_=true;}
    virtual void advance_impl(double t)=0;
    virtual void validate_target(double)const{}
public:
    virtual ~Session()=default;
    bool faulted()const noexcept{return faulted_;}
    // A backend may have accepted some internal intervals before a later
    // interval fails. Do not expose a partial state with stale accumulators.
    // Invalid time requests are rejected before calling the backend.
    void advance(double t){
        require_usable();
        if(!std::isfinite(t)||!(t>sample().time_s))throw std::invalid_argument("Nonincreasing sample request");
        validate_target(t);
        try{advance_impl(t);}catch(...){faulted_=true;throw;}
    }
    virtual const std::vector<Channel>& channels()const=0;
    virtual const std::vector<NodeInfo>& nodes()const=0;
    virtual const std::vector<BranchInfo>& branches()const=0;
    virtual Snapshot sample()const=0;
    virtual const std::vector<Event>& events()const=0;
    virtual Statistics statistics()const=0;
    virtual std::string backend()const=0;
};
inline std::string unit(const std::string& n){
    if(n.rfind("P_",0)==0||n.rfind("Ppc_",0)==0||n.rfind("Pim_",0)==0)return "mmHg";
    if(n.rfind("V_",0)==0||n.rfind("I_",0)==0||n=="external_net_ml"||n=="inventory_ml"||n=="balance_residual_ml")return "mL";
    if(n.rfind("Q_",0)==0)return "mL/s";
    if(n.rfind("Theta_rad_",0)==0)return "rad";
    if(n.rfind("Omega_rad_s_",0)==0)return "rad/s";
    if(n.rfind("KG_m_s_",0)==0)return "m/s";
    if(n.rfind("KG_m_",0)==0)return "m";
    if(n.rfind("zeta_",0)==0||n.rfind("Zeta_",0)==0)return "1";
    throw std::invalid_argument("Missing channel unit: "+n);
}
inline void append_ledger(std::vector<Channel>& c){
    for(const auto* s:{"inventory_ml","external_net_ml","balance_residual_ml"})c.push_back({s,"mL"});
}
inline void validate_channels(const std::vector<Channel>& c){
    std::set<std::string> unique{"time_s"};
    for(const auto& v:c)if(v.name.empty()||v.unit.empty()||!unique.insert(v.name).second)
        throw std::invalid_argument("Duplicate/invalid output channel "+v.name);
}
class HybridSession final:public Session {
    Config cfg_;
    HybridNetwork net_;
    HybridTimeIntegrator solver_;
    Vector transport_;
    std::vector<Channel> channels_;
    std::vector<NodeInfo> nodes_;
    std::vector<BranchInfo> branches_;
    std::vector<Event> events_;
    std::vector<std::size_t> indices_;
    double initial_;
public:
    HybridSession(Config cfg,TimeControls ctl)
        :cfg_(std::move(cfg)),net_(cfg_),solver_(net_,net_.initial(),ctl),
         transport_(cfg_.branches.size(),0.),initial_(net_.inventory(solver_.state())){
        for(const auto& n:cfg_.nodes)nodes_.push_back({n.name,n.activation==Activation::junction?"junction":
            n.activation==Activation::pressure?"pressure_boundary":"storage"});
        for(const auto& b:cfg_.branches)branches_.push_back({canonical_branch(b.name),b.from,b.to});
        const auto& names=net_.names();
        for(std::size_t i=0;i<names.size();++i)if(names[i]!="external_net_ml"){
            indices_.push_back(i);channels_.push_back({names[i],unit(names[i])});
        }
        for(const auto& b:branches_)channels_.push_back({"I_"+b.name,"mL"});
        append_ledger(channels_);validate_channels(channels_);
    }
    HybridSession(const HybridSession&)=delete;
    HybridSession& operator=(const HybridSession&)=delete;
    const std::vector<Channel>& channels()const override{return channels_;}
    const std::vector<NodeInfo>& nodes()const override{return nodes_;}
    const std::vector<BranchInfo>& branches()const override{return branches_;}
    const std::vector<Event>& events()const override{require_usable();return events_;}
    std::string backend()const override{return "hybrid_bdf";}
    double period_s()const{return 60./cfg_.hr;}
    std::vector<int> mode_signature()const{
        require_usable();std::vector<int> result;
        for(const auto mode:solver_.state().modes)result.push_back(static_cast<int>(mode));
        return result;
    }
    Snapshot sample()const override{
        require_usable();
        const auto& s=solver_.state();Snapshot x{s.value.time_s,{}};
        for(auto i:indices_)x.values.push_back(s.value.x[i]);
        x.values.insert(x.values.end(),transport_.begin(),transport_.end());
        const double inv=net_.inventory(s),ext=net_.exchange(s);
        x.values.insert(x.values.end(),{inv,ext,inv-ext-initial_});return x;
    }
private:
    void advance_impl(double t)override{
        const auto result=solver_.advance(t);
        for(std::size_t i=0;i<transport_.size();++i)transport_[i]+=result.net_ml[i];
        for(const auto& e:result.events)events_.push_back({e.t,e.branch,e.kind});
    }
public:
    Statistics statistics()const override{
        require_usable();
        const auto& s=solver_.state();const auto& a=solver_.stats();
        return {initial_,net_.inventory(s),net_.exchange(s),a.max_inventory_drift,a.be+a.bdf2,a.rejected,events_.size()};
    }
};
// Named generic feedback is deliberately a separate BE backend. Do not
// imply the Hybrid or CVSim integration policies are interchangeable.
class BoundFeedbackSession final:public Session {
    Config cfg_;
    bf::Network solver_;
    std::vector<Channel> channels_;
    std::vector<NodeInfo> nodes_;
    std::vector<BranchInfo> branches_;
    std::vector<Event> events_;
    std::vector<std::size_t> indices_;
    std::size_t next_beat_=0;
    bool adaptive_;
    static std::string effector_unit(bf::Kind k){
        switch(k){
        case bf::Kind::heart_rate:return "bpm";
        case bf::Kind::resistance_scale:case bf::Kind::elastance_scale:return "1";
        case bf::Kind::unstressed_volume:return "mL";
        }
        throw std::invalid_argument("Unknown feedback effector kind");
    }
public:
    BoundFeedbackSession(Config cfg,std::vector<bf::Binding> bindings,bf::Controls ctl)
        :cfg_(std::move(cfg)),solver_(cfg_,bindings,ctl),adaptive_(ctl.integration==bf::Integration::adaptive_trapezoid){
        for(const auto& n:cfg_.nodes)nodes_.push_back({n.name,n.activation==Activation::junction?"junction":
            n.activation==Activation::pressure?"pressure_boundary":"storage"});
        for(const auto& b:cfg_.branches)branches_.push_back({canonical_branch(b.name),b.from,b.to});
        const auto& names=solver_.names();
        for(std::size_t i=0;i<names.size();++i)if(names[i]!="external_net_ml"){
            indices_.push_back(i);channels_.push_back({names[i],unit(names[i])});
        }
        for(const auto& b:branches_)channels_.push_back({"I_"+b.name,"mL"});
        for(const auto& c:std::vector<Channel>{{"HR_signal","bpm"},{"cardiac_phase","1"},
                {"beat_count","1"},{"control_tick_count","1"}})channels_.push_back(c);
        for(const auto& b:bindings){
            if(b.name.empty()||b.name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")!=std::string::npos)
                throw std::invalid_argument("Feedback binding name must be an identifier");
            const std::string p="feedback_"+b.name+"_";
            const auto u=effector_unit(b.kind);
            channels_.push_back({p+"filtered","mmHg"});
            channels_.push_back({p+"observed","mmHg"});
            channels_.push_back({p+"command",u});
            channels_.push_back({p+"applied",u});
        }
        append_ledger(channels_);validate_channels(channels_);
    }
    const std::vector<Channel>& channels()const override{return channels_;}
    const std::vector<NodeInfo>& nodes()const override{return nodes_;}
    const std::vector<BranchInfo>& branches()const override{return branches_;}
    const std::vector<Event>& events()const override{require_usable();return events_;}
    std::string backend()const override{return adaptive_?"bound_feedback_trapezoid":"bound_feedback_be";}
    Snapshot sample()const override{
        require_usable();
        const auto& s=solver_.state();const auto& a=solver_.stats();
        Snapshot x{s.time_s,{}};
        for(auto i:indices_)x.values.push_back(s.x[i]);
        const auto& q=solver_.transport();x.values.insert(x.values.end(),q.begin(),q.end());
        x.values.insert(x.values.end(),{solver_.hr(),solver_.phase(),
            static_cast<double>(a.beats),static_cast<double>(a.ticks)});
        for(const auto& c:solver_.channels())x.values.insert(x.values.end(),{c.filtered,c.observed,c.command,c.applied});
        const double inv=solver_.inventory(),ext=solver_.external_net();
        x.values.insert(x.values.end(),{inv,ext,inv-ext-solver_.initial_inventory()});
        return x;
    }
private:
    void validate_target(double t)const override{
        if(t>120)throw std::invalid_argument("Feedback time exceeds 120 seconds");
    }
    void advance_impl(double t)override{
        solver_.advance(t);
        const auto& beats=solver_.beat_events();
        for(;next_beat_<beats.size();++next_beat_)
            events_.push_back({beats[next_beat_],"heart","phase_reset"});
    }
public:
    Statistics statistics()const override{
        require_usable();const auto& a=solver_.stats();
        return {solver_.initial_inventory(),solver_.inventory(),solver_.external_net(),a.mass_error,a.steps,a.rejected,events_.size()};
    }
};
// Sampled multi-effector feedback with the complete supported hybrid
// residual, including leaflet events and coronary constitutive rows.
class HybridFeedbackSession final:public Session {
    HybridFeedbackNetwork solver_;
    std::vector<Channel> channels_;
    std::vector<NodeInfo> nodes_;
    std::vector<BranchInfo> branches_;
    std::vector<Event> events_;
    std::vector<std::size_t> indices_;
    std::size_t next_event_=0;
    bool adaptive_;
public:
    HybridFeedbackSession(Config cfg,std::vector<HybridFeedbackBinding> bindings,HybridFeedbackControls ctl)
        :solver_(HybridFeedbackNetwork::with_effectors(std::move(cfg),std::move(bindings),ctl)),adaptive_(ctl.adaptive){
        for(const auto& n:solver_.config().nodes)nodes_.push_back({n.name,n.activation==Activation::junction?"junction":
            n.activation==Activation::pressure?"pressure_boundary":"storage"});
        for(const auto& b:solver_.config().branches)branches_.push_back({canonical_branch(b.name),b.from,b.to});
        const auto& names=solver_.names();
        for(std::size_t i=0;i<names.size();++i)if(names[i]!="external_net_ml"){
            indices_.push_back(i);channels_.push_back({names[i],unit(names[i])});
        }
        for(const auto& b:branches_)channels_.push_back({"I_"+b.name,"mL"});
        channels_.push_back({"HR_signal","bpm"});
        channels_.push_back({"control_tick_count","1"});
        channels_.push_back({"cardiac_phase","1"});
        channels_.push_back({"beat_count","1"});
        if(adaptive_)for(const auto* n:{"integration_be_steps","integration_bdf2_steps","integration_restarts",
            "integration_zero_area_be_steps","integration_rejected","integration_max_defect"})
            channels_.push_back({n,"1"});
        for(const auto& b:solver_.channels()){
            if(b.name.empty()||b.name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")!=std::string::npos)
                throw std::invalid_argument("Feedback binding name must be an identifier");
            const std::string p="feedback_"+b.name+"_";
            channels_.push_back({p+"filtered","mmHg"});
            channels_.push_back({p+"observed","mmHg"});
            const std::string u=b.kind==HybridEffector::heart_rate?"bpm":b.kind==HybridEffector::unstressed_volume?"mL":"1";
            channels_.push_back({p+"applied",u});
            channels_.push_back({p+"command",u});
        }
        append_ledger(channels_);validate_channels(channels_);
    }
    const std::vector<Channel>& channels()const override{return channels_;}
    const std::vector<NodeInfo>& nodes()const override{return nodes_;}
    const std::vector<BranchInfo>& branches()const override{return branches_;}
    const std::vector<Event>& events()const override{require_usable();return events_;}
    std::string backend()const override{return adaptive_?"hybrid_feedback_bdf":"hybrid_feedback_be";}
    double period_s()const{return 60./solver_.config().hr;}
    double control_interval_s()const{return solver_.control_interval_s();}
    bool variable_rate()const{return solver_.variable_rate();}
    double variable_period_upper_bound_s()const{return solver_.variable_period_upper_bound_s();}
    // Used only by event-phase periodic analysis. Expose intermediate
    // accepted control-tick states to the orbit comparison as well.
    bool advance_phase_or_tick(double phase){
        require_usable();
        try{
            const bool reached=solver_.advance_phase_or_tick(phase);
            append_new_events();return reached;
        }catch(...){mark_faulted();throw;}
    }
    double feedback_history_warmup_s()const{return solver_.feedback_history_warmup_s();}
    std::size_t controller_ticks()const{require_usable();return solver_.stats().ticks;}
    HybridFeedbackNetwork::PeriodicHistory periodic_history()const{
        require_usable();return solver_.periodic_history();
    }
    std::vector<int> mode_signature()const{
        require_usable();std::vector<int> result;
        for(const auto m:solver_.state().modes)result.push_back(static_cast<int>(m));
        return result;
    }
    Snapshot sample()const override{
        require_usable();const auto& s=solver_.state().value;
        Snapshot x{s.time_s,{}};
        for(auto i:indices_)x.values.push_back(s.x[i]);
        const auto& q=solver_.transport_ml();x.values.insert(x.values.end(),q.begin(),q.end());
        x.values.insert(x.values.end(),{solver_.heart_rate(),static_cast<double>(solver_.stats().ticks),
            solver_.cardiac_phase(),static_cast<double>(solver_.beat_count())});
        if(adaptive_){const auto& a=solver_.stats();x.values.insert(x.values.end(),{
            static_cast<double>(a.be),static_cast<double>(a.bdf2),static_cast<double>(a.restarts),
            static_cast<double>(a.zero_area_be),static_cast<double>(a.rejected),a.max_accepted_estimate});}
        for(const auto& b:solver_.channels())x.values.insert(x.values.end(),{b.filtered,b.observed,b.applied,b.command});
        const double inv=solver_.inventory_ml(),ext=solver_.external_ml();
        x.values.insert(x.values.end(),{inv,ext,inv-ext-solver_.initial_inventory_ml()});return x;
    }
private:
    void validate_target(double t)const override{
        if(t>120)throw std::invalid_argument("Hybrid feedback time exceeds 120 seconds");
    }
    void append_new_events(){
        const auto& ev=solver_.events();
        for(;next_event_<ev.size();++next_event_){
            const auto& e=ev[next_event_];events_.push_back({e.t,e.branch,e.kind});
        }
    }
    void advance_impl(double t)override{
        solver_.advance(t);append_new_events();
    }
public:
    Statistics statistics()const override{
        require_usable();const auto& a=solver_.stats();
        return {solver_.initial_inventory_ml(),solver_.inventory_ml(),solver_.external_ml(),
            a.mass_error,a.steps,a.rejected,events_.size()};
    }
};
class CVSimSession final:public Session {
    cv::EventVolumeModel solver_;
    std::vector<Channel> channels_;
    std::vector<NodeInfo> nodes_;
    std::vector<BranchInfo> branches_;
    std::vector<Event> events_;
    std::size_t last_event_=0;
    static constexpr std::array<const char*,21> node_names{
        "AO","Brachiocephalic","UpperArtery","UpperVein","SVC","ThoracicAO","AbdominalAO",
        "RenalArtery","RenalVein","SplanchnicArtery","SplanchnicVein","LegArtery","LegVein",
        "AbdominalVein","IVC","RA","RV","PA","PV","LA","LV"};
    static constexpr std::array<const char*,24> branch_names{
        "AV","Brachiocephalic","UpperArterial","UpperBed","UpperReturn","SVCReturn","DescendingAO",
        "AbdominalAO","RenalArterial","RenalBed","RenalReturn","SplanchnicArterial","SplanchnicBed",
        "SplanchnicReturn","LegArterial","LegBed","LegReturn","AbdominalReturn","IVCReturn","TV",
        "PValve","PulmonaryBed","PulmonaryVenous","MV"};
public:
    CVSimSession(cv::Parameters p,cv::V21 pressure,cv::TiltSchedule tilt,bool feedback,cv::EventControls ctl)
        :solver_(p,pressure,tilt,feedback,ctl){
        for(auto n:node_names)nodes_.push_back({n,"storage"});
        for(std::size_t i=0;i<branch_names.size();++i){
            const auto& b=cv::EventGraph::edges[i];
            branches_.push_back({branch_names[i],node_names[b.a],node_names[b.b]});
        }
        for(const auto& n:nodes_)channels_.push_back({"P_"+n.name,"mmHg"});
        for(const auto& n:nodes_)channels_.push_back({"V_"+n.name,"mL"});
        for(const auto& b:branches_)channels_.push_back({"Q_"+b.name,"mL/s"});
        for(const auto& b:branches_)channels_.push_back({"I_"+b.name,"mL"});
        for(auto c:std::vector<Channel>{{"HR_signal","bpm"},{"cardiac_phase","1"},{"tilt_angle","deg"},
            {"P_thoracic","mmHg"},{"fluid_loss","mL"},{"atrial_count","1"},{"ventricular_count","1"}})channels_.push_back(c);
        for(std::size_t i=0;i<4;++i){
            channels_.push_back({"R_control_"+std::to_string(i),"mmHg s/mL"});
            channels_.push_back({"V0_control_"+std::to_string(i),"mL"});
        }
        append_ledger(channels_);validate_channels(channels_);
    }
    const std::vector<Channel>& channels()const override{return channels_;}
    const std::vector<NodeInfo>& nodes()const override{return nodes_;}
    const std::vector<BranchInfo>& branches()const override{return branches_;}
    const std::vector<Event>& events()const override{require_usable();return events_;}
    std::string backend()const override{return "cvsim21_events";}
    Snapshot sample()const override{
        require_usable();
        const auto f=solver_.fields();const auto& v=solver_.volume();const auto& q=solver_.transport();
        const auto& c=solver_.clock();const auto& e=solver_.effects();
        Snapshot s{solver_.time(),{}};
        for(const auto& a:{f.p,v})s.values.insert(s.values.end(),a.begin(),a.end());
        s.values.insert(s.values.end(),f.q.begin(),f.q.end());s.values.insert(s.values.end(),q.begin(),q.end());
        s.values.insert(s.values.end(),{e.hr,c.phase(),f.forcing.angle_deg,f.forcing.thoracic,solver_.loss(),
            static_cast<double>(c.atrial_count()),static_cast<double>(c.ventricular_count())});
        for(std::size_t i=0;i<4;++i)s.values.insert(s.values.end(),{e.resistance[i],e.v0[i]});
        const double inv=std::accumulate(v.begin(),v.end(),0.),ext=-solver_.loss();
        s.values.insert(s.values.end(),{inv,ext,inv-ext-solver_.initial_volume()});return s;
    }
private:
    void advance_impl(double t)override{
        solver_.advance(t);const auto& ev=solver_.events();
        for(;last_event_<ev.size();++last_event_){
            const auto& e=ev[last_event_];
            if(e.ventricle)events_.push_back({e.time,"ventricles","onset"});
            if(e.atrium)events_.push_back({e.time,"atria","onset"});
        }
    }
public:
    Statistics statistics()const override{
        require_usable();
        const auto& s=solver_.stats();const auto& v=solver_.volume();
        return {solver_.initial_volume(),std::accumulate(v.begin(),v.end(),0.),-solver_.loss(),
            s.mass_error,s.accepted,s.rejected,events_.size()};
    }
};
using Sink=std::function<void(const Snapshot&)>;
inline void run(Session& s,double duration,unsigned hz,const Sink& sink){
    if(!sink||!std::isfinite(duration)||duration<=0||duration>120||hz==0||hz>2048)
        throw std::invalid_argument("Invalid transient run");
    const double count=duration*hz;
    if(std::abs(count-std::round(count))>1e-9)throw std::invalid_argument("duration must be an integer number of sample intervals");
    const auto n=static_cast<std::size_t>(std::llround(count));
    if(n<1||n>250000)throw std::invalid_argument("Invalid sample count");
    if(s.sample().time_s!=0)throw std::invalid_argument("Run requires fresh session");
    const auto emit=[&](){
        auto x=s.sample();
        if(x.values.size()!=s.channels().size()||!std::isfinite(x.time_s)||!implicit_detail::finite(x.values))
            throw std::runtime_error("Invalid snapshot");
        sink(x);
    };
    emit();
    for(std::size_t i=1;i<=n;++i){s.advance(static_cast<double>(i)/hz);emit();}
}
} // namespace eon::cardio::experimental::transient
