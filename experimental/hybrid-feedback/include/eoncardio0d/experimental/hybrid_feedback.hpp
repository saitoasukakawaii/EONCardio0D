#pragma once
#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <eoncardio0d/experimental/feedback.hpp>
#include <memory>
#include <set>

namespace eon::cardio::experimental {

// Fixed-HR, sampled RESISTANCE feedback for the fully implicit hybrid
// residual. Unlike the simple bound-feedback backend, valve/contact and
// coronary equations remain in the same nonlinear solve. No rate-dependent
// activation remapping or zero-area consistency claim is made here.
struct HybridResistanceBinding {
    std::string name,sensor,branch;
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
};
struct HybridFeedbackStats {
    std::size_t ticks=0,steps=0,events=0;
    double mass_error=0,local_error=0,remap_error=0;
};

class HybridFeedbackNetwork {
    struct BindingState {
        HybridResistanceBinding b;
        std::size_t sensor,branch;
        double baseline,filtered,observed,scale=1;
        DelayedFirstOrder filter;
        BindingState(HybridResistanceBinding x,std::size_t p,std::size_t q,double r,double initial)
            :b(std::move(x)),sensor(p),branch(q),baseline(r),filtered(initial),observed(initial),
             filter(0,1,1,b.tau,b.delay,b.lower,b.upper){}
    };
    Config cfg_;
    HybridFeedbackControls c_;
    std::unique_ptr<HybridNetwork> net_;
    HybridNetwork::State state_;
    std::vector<BindingState> feedback_;
    Vector transport_;
    std::vector<HybridNetwork::Event> events_;
    std::size_t tick_=1;
    double initial_=0;
    HybridFeedbackStats stats_;
    static constexpr double pa_per_mmhg=133.322387415;
    static constexpr double ml_to_m3=1e-6;
    static constexpr double eps=2e-12;
    HybridFeedbackNetwork(const HybridFeedbackNetwork& x)
        :cfg_(x.cfg_),c_(x.c_),net_(std::make_unique<HybridNetwork>(cfg_)),state_(x.state_),
         feedback_(x.feedback_),transport_(x.transport_),events_(x.events_),tick_(x.tick_),
         initial_(x.initial_),stats_(x.stats_){}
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
    void controller(){
        auto next=cfg_;
        const double time=static_cast<double>(tick_)*c_.control_dt;
        for(auto& b:feedback_){
            b.filtered+=(-std::expm1(-c_.control_dt/b.b.filter_tau))*(b.observed-b.filtered);
            b.observed=state_.value.x[b.sensor];
            b.scale=b.filter.advance(time,1+b.b.gain*(b.b.setpoint-b.filtered));
            set_resistance(next,b.branch,b.baseline*b.scale);
        }
        if(!feedback_.empty())remap(std::move(next));
        ++tick_;++stats_.ticks;
    }
    void integrate(double end){
        while(state_.value.time_s<end){
            if(stats_.steps>=c_.attempt_budget)throw SolveFailure("Hybrid feedback step budget");
            const double t=state_.value.time_s,control=static_cast<double>(tick_)*c_.control_dt;
            const double boundary=std::min(control,end);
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
            if(std::abs(target-control)<=eps)controller();
        }
    }
    std::size_t pressure_index(const std::string& name)const{
        const auto p=std::find_if(cfg_.nodes.begin(),cfg_.nodes.end(),[&](const Node& n){return n.name==name;});
        if(p==cfg_.nodes.end()||p->activation!=Activation::pressure)
            throw std::invalid_argument("Coupling port is not a prescribed pressure: "+name);
        return static_cast<std::size_t>(p-cfg_.nodes.begin());
    }
public:
    HybridFeedbackNetwork(Config cfg,std::vector<HybridResistanceBinding> bindings={},HybridFeedbackControls c={})
        :cfg_(std::move(cfg)),c_(c),net_(std::make_unique<HybridNetwork>(cfg_)),state_(net_->initial(0,c_.newton)),
         transport_(cfg_.branches.size(),0.),initial_(net_->invariant(state_)){
        if(!implicit_detail::finite({c.control_dt,c.max_dt,c.root_tol})||
           !(c.max_dt>0&&c.control_dt>=c.max_dt&&c.control_dt<=1&&c.root_tol>0&&c.attempt_budget))
            throw std::invalid_argument("Invalid hybrid feedback controls");
        for(const auto& b:cfg_.branches)if(b.dynamic_valve&&b.dynamic_valve->amin==0)
            throw std::invalid_argument("Zero-area valve parameter remapping not qualified");
        std::set<std::string> names;std::set<std::size_t> branches;
        for(auto b:bindings){
            if(b.name.empty()||!names.insert(b.name).second||
               !implicit_detail::finite({b.setpoint,b.filter_tau,b.gain,b.tau,b.delay,b.lower,b.upper})||
               !(b.filter_tau>0&&b.tau>0&&b.delay>=0&&b.lower>0&&b.lower<=1&&b.upper>=1))
                throw std::invalid_argument("Invalid hybrid resistance binding");
            const auto j=std::find_if(cfg_.branches.begin(),cfg_.branches.end(),[&](const Branch& x){
                return canonical_branch(x.name)==b.branch;});
            if(j==cfg_.branches.end()||j->r<=0||j->dynamic_valve||j->bed||j->cq!=0||(j->valve&&j->l>0))
                throw std::invalid_argument("Unsupported resistance effector: "+b.branch);
            const auto k=static_cast<std::size_t>(j-cfg_.branches.begin()),p=net_->dof("P_"+b.sensor);
            if(!branches.insert(k).second)throw std::invalid_argument("Duplicate resistance target");
            feedback_.emplace_back(std::move(b),p,k,j->r,state_.value.x[p]);
        }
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
        for(const auto& b:feedback_)if(b.b.name==name)return b.scale;
        throw std::invalid_argument("Unknown binding");
    }
    std::vector<HybridFeedbackChannel> channels()const{
        std::vector<HybridFeedbackChannel> result;result.reserve(feedback_.size());
        for(const auto& b:feedback_)result.push_back({b.b.name,b.filtered,b.observed,b.scale});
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
