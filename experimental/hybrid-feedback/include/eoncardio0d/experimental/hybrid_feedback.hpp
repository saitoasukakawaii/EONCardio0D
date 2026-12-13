#pragma once
#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <eoncardio0d/experimental/feedback.hpp>
#include <memory>
#include <set>

namespace eon::cardio::experimental {

// Fixed-HR, sampled multi-effector feedback for the fully implicit hybrid
// residual. Unlike the simple bound-feedback backend, valve/contact and
// coronary equations remain in the same nonlinear solve. No rate-dependent
// activation remapping or zero-area consistency claim is made here.
struct HybridResistanceBinding {
    std::string name,sensor,branch;
    double setpoint,filter_tau,gain,tau,delay,lower,upper;
};
// Preserve the original resistance-only aggregate and constructor for
// existing coupling applications. Generic bindings have an explicit target.
enum class HybridEffector { resistance_scale, elastance_scale, unstressed_volume };
struct HybridFeedbackBinding {
    std::string name,sensor,target;
    HybridEffector kind;
    double setpoint,filter_tau,gain,tau,delay,lower,upper;
};
struct HybridFeedbackControls {
    double control_dt=.01,max_dt=.001,root_tol=1e-9;
    std::size_t attempt_budget=2000000;
    NewtonOptions newton{};
};
struct HybridFeedbackChannel {
    std::string name;
    double filtered,observed,applied;
    HybridEffector kind;
    double command;
};
struct HybridFeedbackStats {
    std::size_t ticks=0,steps=0,events=0;
    double mass_error=0,local_error=0,remap_error=0;
    std::size_t latch_count=0;
    double max_latch_pressure_jump=0;
};

class HybridFeedbackNetwork {
    struct BindingState {
        HybridFeedbackBinding b;
        std::size_t sensor,target;
        double baseline,neutral,filtered,observed,command,applied;
        DelayedFirstOrder filter;
        BindingState(HybridFeedbackBinding x,std::size_t p,std::size_t q,double physical,double nominal,double initial)
            :b(std::move(x)),sensor(p),target(q),baseline(physical),neutral(nominal),
             filtered(initial),observed(initial),command(nominal),applied(nominal),
             filter(0,nominal,nominal,b.tau,b.delay,b.lower,b.upper){}
    };
    Config cfg_;
    HybridFeedbackControls c_;
    std::unique_ptr<HybridNetwork> net_;
    HybridNetwork::State state_;
    std::vector<BindingState> feedback_;
    Vector transport_;
    std::vector<HybridNetwork::Event> events_;
    std::size_t tick_=1,beat_=1;
    bool has_latched_=false;
    double initial_=0;
    HybridFeedbackStats stats_;
    static constexpr double pa_per_mmhg=133.322387415;
    static constexpr double ml_to_m3=1e-6;
    static constexpr double eps=2e-12;
    HybridFeedbackNetwork(const HybridFeedbackNetwork& x)
        :cfg_(x.cfg_),c_(x.c_),net_(std::make_unique<HybridNetwork>(cfg_)),state_(x.state_),
         feedback_(x.feedback_),transport_(x.transport_),events_(x.events_),tick_(x.tick_),
         beat_(x.beat_),has_latched_(x.has_latched_),initial_(x.initial_),stats_(x.stats_){}
    HybridFeedbackNetwork& operator=(HybridFeedbackNetwork&&)=default;

    // The expanded coronary branch and the owner of its constitutive row
    // must receive the same parameter. Otherwise the coronary residual
    // would use the old value or reject the inconsistent expanded config.
    static void set_resistance(Config& cfg,std::size_t j,double r){
        if(!std::isfinite(r)||r<=0)throw SolveFailure("Invalid controlled resistance");
        auto& edge=cfg.branches.at(j);edge.r=r;
        for(auto& d:cfg.coronary){
            if(edge.name==d.name+".in")d.r1=r;
            else if(edge.name==d.name+".mid")d.rm=r;
            else if(edge.name==d.name+".out")d.r2=r;
        }
    }
    void remap(Config next){
        auto model=std::make_unique<HybridNetwork>(next);
        if(model->names()!=net_->names())throw std::logic_error("Feedback/port update changed topology");
        const auto previous=net_->system(state_.modes,true);
        const auto sys=model->system(state_.modes,true);
        if(sys.differential!=previous.differential)throw std::logic_error("Changed differential partition");
        auto mapped=consistent_initial(sys,state_.value.time_s,state_.value.x,state_.value.xdot,c_.newton);
        for(std::size_t i=0;i<sys.differential.size();++i)if(sys.differential[i]){
            const double error=std::abs(mapped.x[i]-state_.value.x[i]);
            stats_.remap_error=std::max(stats_.remap_error,error);
            if(error!=0)throw SolveFailure("Parameter reset modified differential state");
        }
        // Keep leaflet active modes; a release caused by the pressure reset
        // is handled by HybridNetwork::advance at the current time.
        state_.value=std::move(mapped);cfg_=std::move(next);net_=std::move(model);
    }
    static void apply(Config& next,const BindingState& b){
        switch(b.b.kind){
        case HybridEffector::resistance_scale:
            set_resistance(next,b.target,b.baseline*b.applied);break;
        case HybridEffector::elastance_scale:{
            const double ea=b.baseline*b.applied;
            if(!std::isfinite(ea)||ea<=0)throw SolveFailure("Invalid controlled active elastance");
            next.nodes.at(b.target).ea=ea;break;
        }
        case HybridEffector::unstressed_volume:
            if(!std::isfinite(b.applied)||b.applied<0)throw SolveFailure("Invalid controlled V0");
            next.nodes.at(b.target).v0=b.applied;break;
        }
    }
    // All cosine inotropy targets are relaxed at phase zero. At a shared
    // beat/control boundary latch the OLD sampled command before sampling.
    // No resistance/V0 remap is combined with this pressure-jump audit.
    void latch(){
        Config next=cfg_;
        std::vector<std::pair<std::size_t,double>> before;
        std::vector<std::pair<std::size_t,double>> changed;
        for(std::size_t i=0;i<feedback_.size();++i){
            auto& b=feedback_[i];
            if(b.b.kind!=HybridEffector::elastance_scale||b.applied==b.command)continue;
            const auto p=net_->dof("P_"+cfg_.nodes.at(b.target).name);
            before.emplace_back(p,state_.value.x[p]);changed.emplace_back(i,b.applied);
            b.applied=b.command;apply(next,b);
        }
        if(!changed.empty()){
            remap(std::move(next));
            for(const auto& p:before){
                const double jump=std::abs(state_.value.x[p.first]-p.second);
                stats_.max_latch_pressure_jump=std::max(stats_.max_latch_pressure_jump,jump);
                if(jump>1e-7)throw SolveFailure("Relaxed elastance latch pressure discontinuity");
            }
            for(const auto& entry:changed){
                const auto& b=feedback_[entry.first];const double t=state_.value.time_s;
                events_.push_back({"feedback_"+b.b.name,"elastance_latch",t,t,t,entry.second,b.applied});
                ++stats_.events;
            }
        }
        ++beat_;++stats_.latch_count;
    }
    void controller(){
        auto next=cfg_;
        const double time=static_cast<double>(tick_)*c_.control_dt;
        for(auto& b:feedback_){
            b.filtered+=(-std::expm1(-c_.control_dt/b.b.filter_tau))*(b.observed-b.filtered);
            b.observed=state_.value.x[b.sensor];
            b.command=b.filter.advance(time,b.neutral+b.b.gain*(b.b.setpoint-b.filtered));
            if(b.b.kind!=HybridEffector::elastance_scale){b.applied=b.command;apply(next,b);}
        }
        if(!feedback_.empty())remap(std::move(next));
        ++tick_;++stats_.ticks;
    }
    void integrate(double end){
        while(state_.value.time_s<end){
            if(stats_.steps>=c_.attempt_budget)throw SolveFailure("Hybrid feedback step budget");
            const double t=state_.value.time_s,control=static_cast<double>(tick_)*c_.control_dt;
            const double beat=has_latched_?static_cast<double>(beat_)*(60./cfg_.hr):std::numeric_limits<double>::infinity();
            const double boundary=std::min({control,end,beat});
            const double target=boundary-t<=c_.max_dt+eps?boundary:t+c_.max_dt;
            if(!(target>t))throw SolveFailure("Unrepresentable hybrid feedback step");
            const auto a=net_->advance(state_,target,c_.root_tol,8,c_.newton);
            if(a.substeps>c_.attempt_budget-stats_.steps)throw SolveFailure("Hybrid feedback substep budget");
            double local=0.;
            for(const auto& n:cfg_.nodes)if(n.activation!=Activation::pressure&&n.activation!=Activation::junction){
                const auto v=net_->dof("V_"+n.name);double in=0.;
                for(std::size_t j=0;j<cfg_.branches.size();++j){
                    const auto& b=cfg_.branches[j];
                    in+=((b.to==n.name?1.:0.)-(b.from==n.name?1.:0.))*a.net_ml[j];
                }
                local=std::max(local,std::abs(a.state.value.x[v]-state_.value.x[v]-in));
            }
            const double mass=std::abs(net_->invariant(a.state)-initial_);
            if(!implicit_detail::finite({mass,local})||mass>1e-7||local>1e-7)
                throw SolveFailure("Hybrid feedback conservation audit");
            for(std::size_t j=0;j<transport_.size();++j)transport_[j]+=a.net_ml[j];
            stats_.steps+=a.substeps;stats_.events+=a.events.size();
            stats_.mass_error=std::max(stats_.mass_error,mass);
            stats_.local_error=std::max(stats_.local_error,local);
            events_.insert(events_.end(),a.events.begin(),a.events.end());
            state_=a.state;
            // Only an actual scheduled boundary may fire the latch.
            // Coalesce numerically coincident controller/beat boundaries.
            if(has_latched_){
                const bool coalesced=std::abs(control-beat)<=eps&&(target==control||target==beat);
                if(target==beat||coalesced)latch();
                if(target==control||coalesced)controller();
            }else if(std::abs(target-control)<=eps)controller();
        }
    }
    std::size_t pressure_index(const std::string& name)const{
        const auto p=std::find_if(cfg_.nodes.begin(),cfg_.nodes.end(),[&](const Node& n){return n.name==name;});
        if(p==cfg_.nodes.end()||p->activation!=Activation::pressure)
            throw std::invalid_argument("Coupling port is not a prescribed pressure: "+name);
        return static_cast<std::size_t>(p-cfg_.nodes.begin());
    }
    struct GenericTag {};
    static std::vector<HybridFeedbackBinding> resistance_bindings(std::vector<HybridResistanceBinding> bindings){
        std::vector<HybridFeedbackBinding> result;result.reserve(bindings.size());
        for(auto& b:bindings)result.push_back({std::move(b.name),std::move(b.sensor),std::move(b.branch),
            HybridEffector::resistance_scale,b.setpoint,b.filter_tau,b.gain,b.tau,b.delay,b.lower,b.upper});
        return result;
    }
    HybridFeedbackNetwork(Config cfg,std::vector<HybridFeedbackBinding> bindings,HybridFeedbackControls c,GenericTag)
        :cfg_(std::move(cfg)),c_(c),net_(std::make_unique<HybridNetwork>(cfg_)),state_(net_->initial(0,c_.newton)),
         transport_(cfg_.branches.size(),0.),initial_(net_->invariant(state_)){
        if(!implicit_detail::finite({c.control_dt,c.max_dt,c.root_tol})||
           !(c.max_dt>0&&c.control_dt>=c.max_dt&&c.control_dt<=1&&c.root_tol>0&&c.attempt_budget))
            throw std::invalid_argument("Invalid hybrid feedback controls");
        for(const auto& b:cfg_.branches)if(b.dynamic_valve&&b.dynamic_valve->amin==0)
            throw std::invalid_argument("Zero-area valve parameter remapping not qualified");
        std::set<std::string> names;std::set<std::pair<HybridEffector,std::size_t>> targets;
        for(auto b:bindings){
            if(b.name.empty()||!names.insert(b.name).second||
               !implicit_detail::finite({b.setpoint,b.filter_tau,b.gain,b.tau,b.delay,b.lower,b.upper})||
               !(b.filter_tau>0&&b.tau>0&&b.delay>=0&&b.lower<=b.upper))
                throw std::invalid_argument("Invalid hybrid feedback binding");
            std::size_t k=0;double baseline=1.,neutral=1.;
            if(b.kind==HybridEffector::resistance_scale){
                const auto j=std::find_if(cfg_.branches.begin(),cfg_.branches.end(),[&](const Branch& x){
                    return canonical_branch(x.name)==b.target;});
                if(j==cfg_.branches.end()||j->r<=0||j->dynamic_valve||j->bed||j->cq!=0||(j->valve&&j->l>0))
                    throw std::invalid_argument("Unsupported resistance effector: "+b.target);
                k=static_cast<std::size_t>(j-cfg_.branches.begin());baseline=j->r;
            }else{
                const auto n=std::find_if(cfg_.nodes.begin(),cfg_.nodes.end(),[&](const Node& x){return x.name==b.target;});
                if(n==cfg_.nodes.end())throw std::invalid_argument("Unknown storage effector: "+b.target);
                k=static_cast<std::size_t>(n-cfg_.nodes.begin());
                const bool coronary_internal=std::any_of(cfg_.coronary.begin(),cfg_.coronary.end(),[&](const CoronaryLayer& x){
                    return n->name==x.name+".a"||n->name==x.name+".v";});
                const bool paired=std::any_of(cfg_.diaphragms.begin(),cfg_.diaphragms.end(),[&](const Diaphragm& x){
                    return n->name==x.atrium||n->name==x.ventricle;});
                if(coronary_internal||paired||n->beta!=0||n->s!=0||n->slope!=0||n->pactive!=0)
                    throw std::invalid_argument("Storage effector requires independent linear storage: "+b.target);
                if(b.kind==HybridEffector::elastance_scale){
                    if(n->activation!=Activation::cosine||n->ea<=0||
                       n->start+n->rise+n->fall>60./cfg_.hr)
                        throw std::invalid_argument("Elastance effector requires nonwrapping active cosine chamber: "+b.target);
                    baseline=n->ea;has_latched_=true;
                }else if(b.kind==HybridEffector::unstressed_volume){
                    if(n->activation!=Activation::passive)throw std::invalid_argument("V0 effector requires passive storage: "+b.target);
                    neutral=n->v0;
                }else throw std::invalid_argument("Unsupported hybrid effector");
            }
            if(!targets.emplace(b.kind,k).second||
               !(b.lower<=neutral&&neutral<=b.upper)||
               (b.kind==HybridEffector::unstressed_volume?b.lower<0:b.lower<=0))
                throw std::invalid_argument("Duplicate or inadmissible hybrid effector bounds");
            const auto p=net_->dof("P_"+b.sensor);
            feedback_.emplace_back(std::move(b),p,k,baseline,neutral,state_.value.x[p]);
        }
    }
public:
    HybridFeedbackNetwork(Config cfg,std::vector<HybridResistanceBinding> bindings={},HybridFeedbackControls c={})
        :HybridFeedbackNetwork(std::move(cfg),resistance_bindings(std::move(bindings)),c,GenericTag{}){}
    static HybridFeedbackNetwork with_effectors(Config cfg,std::vector<HybridFeedbackBinding> bindings,HybridFeedbackControls c={}){
        return HybridFeedbackNetwork(std::move(cfg),std::move(bindings),c,GenericTag{});
    }
    std::unique_ptr<HybridFeedbackNetwork> clone()const{
        return std::unique_ptr<HybridFeedbackNetwork>(new HybridFeedbackNetwork(*this));
    }
    double time_s()const{return state_.value.time_s;}
    const HybridNetwork::State& state()const{return state_;}
    const Vector& transport_ml()const{return transport_;}
    const HybridFeedbackStats& stats()const{return stats_;}
    const std::vector<HybridNetwork::Event>& events()const{return events_;}
    const std::vector<std::string>& names()const{return net_->names();}
    std::size_t dof(const std::string& n)const{return net_->dof(n);}
    double inventory_ml()const{return net_->inventory(state_);}
    double external_ml()const{return net_->exchange(state_);}
    double initial_inventory_ml()const{return initial_;}
    double scale(const std::string& name)const{
        for(const auto& b:feedback_)if(b.b.name==name){
            if(b.b.kind==HybridEffector::unstressed_volume)throw std::invalid_argument("V0 is a volume, not a scale");
            return b.applied;
        }
        throw std::invalid_argument("Unknown binding");
    }
    double applied(const std::string& name)const{
        for(const auto& b:feedback_)if(b.b.name==name)return b.applied;
        throw std::invalid_argument("Unknown binding");
    }
    std::vector<HybridFeedbackChannel> channels()const{
        std::vector<HybridFeedbackChannel> result;result.reserve(feedback_.size());
        for(const auto& b:feedback_)result.push_back({b.b.name,b.filtered,b.observed,b.applied,b.b.kind,b.command});
        return result;
    }
    const Config& config()const{return cfg_;}
    void advance(double end){
        if(!std::isfinite(end)||end<=time_s()||end>120)throw std::invalid_argument("Invalid hybrid feedback end");
        auto candidate=clone();candidate->integrate(end);*this=std::move(*candidate);
    }
    // EONCardioCoupling native held-pressure contract: SI static gauge
    // pressures, integrated volume positive INTO this 0D domain.
    // The complete trial is transactional, including controller delay queues.
    Vector advance_ports(double t,double h,const std::vector<std::string>& ports,const Vector& pa){
        if(t!=time_s()||!std::isfinite(h)||h<=0||!std::isfinite(t+h)||t+h<=t||t+h>120||
           ports.empty()||ports.size()!=pa.size()||!implicit_detail::finite(pa))
            throw std::invalid_argument("Invalid held-pressure port request");
        std::set<std::string> unique;
        auto candidate=clone();auto next=candidate->cfg_;
        for(std::size_t i=0;i<ports.size();++i){
            if(!unique.insert(ports[i]).second)throw std::invalid_argument("Duplicate pressure port");
            next.nodes[pressure_index(ports[i])].pext=pa[i]/pa_per_mmhg;
        }
        candidate->remap(std::move(next));
        candidate->integrate(t+h);
        Vector inward(ports.size(),0.);
        for(std::size_t j=0;j<cfg_.branches.size();++j){
            const auto& b=cfg_.branches[j];const double dv=(candidate->transport_[j]-transport_[j])*ml_to_m3;
            for(std::size_t i=0;i<ports.size();++i)
                inward[i]+=((b.from==ports[i]?1.:0.)-(b.to==ports[i]?1.:0.))*dv;
        }
        if(!implicit_detail::finite(inward))throw SolveFailure("Nonfinite port volume");
        *this=std::move(*candidate);return inward;
    }
    static constexpr double pressure_pa_per_mmhg(){return pa_per_mmhg;}
};
} // namespace eon::cardio::experimental
