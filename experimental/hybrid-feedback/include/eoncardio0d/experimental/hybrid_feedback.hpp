#pragma once
#include <eoncardio0d/experimental/hybrid_time.hpp>
#include <eoncardio0d/experimental/feedback.hpp>
#include <memory>
#include <set>
#include <sstream>
#include <iomanip>
#include <locale>
#include <cstdint>

namespace eon::cardio::experimental {

// Sampled multi-effector feedback for the fully implicit hybrid
// residual. Unlike the simple bound-feedback backend, valve/contact and
// coronary equations remain in the same nonlinear solve. No rate-dependent
// activation formula recalibration is made here.
// Variable HR warps independent cosine activation in nominal phase only.
struct HybridResistanceBinding {
    std::string name,sensor,branch;
    double setpoint,filter_tau,gain,tau,delay,lower,upper;
};
// Preserve the original resistance-only aggregate and constructor for
// existing coupling applications. Generic bindings have an explicit target.
enum class HybridEffector { resistance_scale, elastance_scale, unstressed_volume, heart_rate };
struct HybridFeedbackBinding {
    std::string name,sensor,target;
    HybridEffector kind;
    double setpoint,filter_tau,gain,tau,delay,lower,upper;
};
struct HybridFeedbackControls {
    double control_dt=.01,max_dt=.001,root_tol=1e-9;
    std::size_t attempt_budget=2000000;
    NewtonOptions newton{};
    bool adaptive=false;
    double min_dt=1e-8,relative=1e-4,absolute_factor=1e-6;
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
    std::size_t zero_area_remaps=0;
    double max_zero_area_history_error=0;
    std::size_t attempts=0,rejected=0,be=0,bdf2=0,restarts=0,zero_area_be=0;
    double max_accepted_estimate=0;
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
    bool has_latched_=false,has_rate_=false;
    // Config::hr remains the nominal activation waveform parameter.
    double hr_=60.,clock_time_=0.,phase_anchor_=0.,initial_=0;
    HybridFeedbackStats stats_;
    std::string identity_;
    static constexpr double pa_per_mmhg=133.322387415;
    static constexpr double ml_to_m3=1e-6;
    static constexpr double eps=2e-12;
    HybridFeedbackNetwork(const HybridFeedbackNetwork& x)
        :cfg_(x.cfg_),c_(x.c_),net_(std::make_unique<HybridNetwork>(cfg_)),state_(x.state_),
         feedback_(x.feedback_),transport_(x.transport_),events_(x.events_),tick_(x.tick_),
         beat_(x.beat_),has_latched_(x.has_latched_),has_rate_(x.has_rate_),hr_(x.hr_),
         clock_time_(x.clock_time_),phase_anchor_(x.phase_anchor_),initial_(x.initial_),stats_(x.stats_),identity_(x.identity_){install_clock(*net_);}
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
    // Only transform the activation-time argument of the base residual.
    // Physical times, rates, contact localization and flux quadrature in
    // HybridNetwork::advance are untouched. Other time-dependent owners
    // are explicitly excluded from the variable-HR subset.
    TimeFunction activation_clock()const{
        if(!has_rate_)return {};
        const double anchor=clock_time_,phase=phase_anchor_,rate=hr_,nominal=60./cfg_.hr;
        return [anchor,phase,rate,nominal](double t){
            const double p=phase+(t-anchor)*(rate/60.);
            if(!std::isfinite(p)||p< -1e-10||p>1.+1e-10)
                throw SolveFailure("Activation time outside current cardiac interval");
            return nominal*std::clamp(p,0.,1.);
        };
    }
    void install_clock(HybridNetwork& model)const{
        const auto age=activation_clock();if(!age)return;
        auto residual=std::move(model.model_.residual);
        auto jacobian=std::move(model.model_.jacobian);
        model.model_.residual=[residual=std::move(residual),age](double t,const Vector& x,const Vector& d){
            return residual(age(t),x,d);
        };
        model.model_.jacobian=[jacobian=std::move(jacobian),age](double t,const Vector& x,const Vector& d,double alpha){
            return jacobian(age(t),x,d,alpha);
        };
    }
    double active_phase(double t)const{
        const double p=phase_anchor_+(t-clock_time_)*(hr_/60.);
        if(!std::isfinite(p)||p< -1e-10||p>1.+1e-10)throw SolveFailure("Invalid continuous cardiac phase");
        return std::clamp(p,0.,1.);
    }
    void remap(Config next){
        auto model=std::make_unique<HybridNetwork>(next);install_clock(*model);
        if(model->names()!=net_->names())throw std::logic_error("Feedback/port update changed topology");
        const auto previous=net_->system(state_.modes,true);
        const auto sys=model->system(state_.modes,true,nullptr,true);
        if(sys.differential!=previous.differential)throw std::logic_error("Changed differential partition");
        auto mapped=consistent_initial(sys,state_.value.time_s,state_.value.x,state_.value.xdot,c_.newton);
        for(std::size_t i=0;i<sys.differential.size();++i)if(sys.differential[i]){
            const double error=std::abs(mapped.x[i]-state_.value.x[i]);
            stats_.remap_error=std::max(stats_.remap_error,error);
            if(error!=0)throw SolveFailure("Parameter reset modified differential state");
        }
        for(const auto& m:model->mynard_)if(m.e.dynamic_valve->amin==0){
            const auto& x=mapped.x;
            const double error=std::max(std::abs(x[m.z]-state_.value.x[m.z]),std::abs(x[m.q]-state_.value.x[m.q]));
            stats_.max_zero_area_history_error=std::max(stats_.max_zero_area_history_error,error);
            if(error!=0||x[m.z]< -1e-12||x[m.z]>1.+1e-12||
               (x[m.z]<=0.&&std::abs(x[m.q])>1e-10))
                throw SolveFailure("Inadmissible zero-area history after remap");
            ++stats_.zero_area_remaps;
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
        case HybridEffector::heart_rate:
            // Live rate belongs to the separate phase clock.
            break;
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
        if(has_rate_){
            for(const auto& n:cfg_.nodes)if(n.activation==Activation::cosine){
                const auto p=net_->dof("P_"+n.name);
                before.emplace_back(p,state_.value.x[p]);
            }
            clock_time_=state_.value.time_s;phase_anchor_=0.;
        }
        if(!changed.empty()||has_rate_){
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
        if(has_rate_){
            const double t=state_.value.time_s;
            events_.push_back({"heart","phase_reset",t,t,t,1.,0.});++stats_.events;
        }
        ++beat_;++stats_.latch_count;
    }
    void controller(){
        auto next=cfg_;
        const double time=static_cast<double>(tick_)*c_.control_dt;
        // Anchor the old-rate interval before applying the new rate.
        if(has_rate_){phase_anchor_=active_phase(state_.value.time_s);clock_time_=state_.value.time_s;}
        for(auto& b:feedback_){
            b.filtered+=(-std::expm1(-c_.control_dt/b.b.filter_tau))*(b.observed-b.filtered);
            b.observed=state_.value.x[b.sensor];
            b.command=b.filter.advance(time,b.neutral+b.b.gain*(b.b.setpoint-b.filtered));
            if(b.b.kind!=HybridEffector::elastance_scale){
                b.applied=b.command;apply(next,b);
                if(b.b.kind==HybridEffector::heart_rate)hr_=b.applied;
            }
        }
        if(!feedback_.empty())remap(std::move(next));
        ++tick_;++stats_.ticks;
    }
    // Exact discrete tangent of a smooth held-pressure BE window. Rows are
    // inward integrated volume ports, columns are commanded pressures (SI).
    // Keep a separate receipt rather than differentiating a future trial.
    struct PortTangent {
        bool valid=true;
        std::vector<std::size_t> p,q;
        Vector mass;
        Matrix incidence,dx,volume;
    };
    bool tangent_eligible(double end)const{
        if(c_.adaptive||has_rate_||!cfg_.hearts.empty()||!cfg_.diaphragms.empty()||!cfg_.coronary.empty())
            return false;
        // Updates at the right endpoint cannot affect preceding transport.
        // An internal remap needs controller sensitivities, not frozen gains.
        if(!feedback_.empty()&&static_cast<double>(tick_)*c_.control_dt<end-eps)return false;
        if(has_latched_&&static_cast<double>(beat_)*(60./cfg_.hr)<end-eps)return false;
        for(const auto& n:cfg_.nodes)
            if((n.activation!=Activation::passive&&n.activation!=Activation::cosine&&
                n.activation!=Activation::pressure&&n.activation!=Activation::junction)||
               n.beta!=0||n.s!=0||n.slope!=0)return false;
        for(const auto& b:cfg_.branches)
            if(b.valve||b.dynamic_valve||b.bed||b.cq!=0||b.k!=0)return false;
        return true;
    }
    PortTangent make_tangent(const std::vector<std::string>& ports)const{
        PortTangent a;const auto n=net_->names().size(),m=ports.size();
        a.mass.assign(n,0.);
        for(const auto& node:cfg_.nodes)
            if(node.activation!=Activation::pressure&&node.activation!=Activation::junction)
                a.mass[net_->dof("V_"+node.name)]=1.;
        a.mass[net_->dof("external_net_ml")]=1.;
        a.incidence.assign(m,Vector(cfg_.branches.size(),0.));
        for(std::size_t j=0;j<cfg_.branches.size();++j){
            const auto& e=cfg_.branches[j];const auto q=net_->dof("Q_"+canonical_branch(e.name));
            a.q.push_back(q);a.mass[q]=e.l;
            for(std::size_t i=0;i<m;++i)
                a.incidence[i][j]=(e.from==ports[i]?1.:0.)-(e.to==ports[i]?1.:0.);
        }
        for(const auto& p:ports)a.p.push_back(net_->dof("P_"+p));
        a.dx.assign(m,Vector(n,0.));a.volume.assign(m,Vector(m,0.));return a;
    }
    void tangent_step(PortTangent& a,const HybridNetwork::Advance& z)const{
        if(!a.valid)return;
        if(z.substeps!=1||!z.events.empty()){a.valid=false;return;}
        const double h=z.state.value.time_s-state_.value.time_s;
        const auto sys=net_->system(state_.modes,false,&state_.value);
        const auto J=sys.jacobian(z.state.value.time_s,z.state.value.x,z.state.value.xdot,1./h);
        try{
            for(std::size_t j=0;j<a.p.size();++j){
                auto rhs=a.dx[j];
                // (F_x+F_d/h) S_new = (F_d/h) S_old - F_p.
                // Prescribed pressure residual is P - p_SI/pa_per_mmhg.
                for(std::size_t k=0;k<rhs.size();++k)rhs[k]*=a.mass[k]/h;
                rhs[a.p[j]]+=1./pa_per_mmhg;
                a.dx[j]=implicit_detail::linear_solve(J,std::move(rhs));
                for(std::size_t i=0;i<a.p.size();++i)
                    for(std::size_t k=0;k<a.q.size();++k)
                        a.volume[i][j]+=h*ml_to_m3*a.incidence[i][k]*a.dx[j][a.q[k]];
            }
            for(const auto& row:a.volume)if(!implicit_detail::finite(row))a.valid=false;
        }catch(const SolveFailure&){a.valid=false;}
    }
    void integrate(double end,PortTangent* tangent=nullptr){
        while(state_.value.time_s<end){
            if(stats_.steps>=c_.attempt_budget||stats_.attempts>=c_.attempt_budget)
                throw SolveFailure("Hybrid feedback step/attempt budget");
            const double t=state_.value.time_s,control=static_cast<double>(tick_)*c_.control_dt;
            const double beat=has_rate_?clock_time_+(1.-phase_anchor_)*60./hr_:
                has_latched_?static_cast<double>(beat_)*(60./cfg_.hr):std::numeric_limits<double>::infinity();
            const double boundary=std::min({control,end,beat});
            // A high-order history never crosses a control remap, phase
            // reset, external port jump or requested output boundary.
            const double target=c_.adaptive?boundary:(boundary-t<=c_.max_dt+eps?boundary:t+c_.max_dt);
            if(!(target>t))throw SolveFailure("Unrepresentable hybrid feedback step");
            HybridNetwork::Advance a;TimeStats time_stats;
            if(c_.adaptive){
                TimeControls ctl;
                ctl.adaptive=true;ctl.initial_dt=c_.max_dt;ctl.max_dt=c_.max_dt;ctl.min_dt=c_.min_dt;
                ctl.relative=c_.relative;ctl.absolute_factor=c_.absolute_factor;
                ctl.root_tol=c_.root_tol;ctl.newton=c_.newton;
                ctl.max_attempts=c_.attempt_budget-stats_.attempts;
                ctl.allow_initial_contact_release=true;
                HybridTimeIntegrator driver(*net_,state_,ctl,activation_clock());
                auto z=driver.advance(target);
                time_stats=z.stats;
                a.state=std::move(z.state);a.net_ml=std::move(z.net_ml);a.events=std::move(z.events);
                a.substeps=time_stats.be+time_stats.bdf2;
            }else{
                a=net_->advance(state_,target,c_.root_tol,8,c_.newton);
                time_stats.attempts=1;time_stats.be=a.substeps;
                if(std::any_of(cfg_.branches.begin(),cfg_.branches.end(),[](const Branch& b){
                    return b.dynamic_valve&&b.dynamic_valve->amin==0;}))time_stats.zero_area_be=a.substeps;
            }
            if(a.substeps>c_.attempt_budget-stats_.steps)throw SolveFailure("Hybrid feedback substep budget");
            double local=0.;
            for(const auto& n:cfg_.nodes)if(n.activation!=Activation::pressure&&n.activation!=Activation::junction){
                const auto v=net_->dof("V_"+n.name);double in=0.;
                for(std::size_t j=0;j<cfg_.branches.size();++j){
                    const auto& b=cfg_.branches[j];
                    in+=((b.to==n.name?1.:0.)-(b.from==n.name?1.:0.))*a.net_ml[j];
                }
                // The KG diaphragm transfers equal/opposite blood volume
                // in addition to branch transport. Its displacement is the
                // conservative coordinate for both BE and BDF2.
                for(const auto& d:cfg_.diaphragms){
                    const auto k=net_->dof("KG_m_"+d.name);
                    in+=((d.ventricle==n.name?1.:0.)-(d.atrium==n.name?1.:0.))*
                        1e6*d.area*(a.state.value.x[k]-state_.value.x[k]);
                }
                local=std::max(local,std::abs(a.state.value.x[v]-state_.value.x[v]-in));
            }
            const double mass=std::abs(net_->invariant(a.state)-initial_);
            const double interval_drift=std::abs(net_->invariant(state_)-initial_)+time_stats.max_inventory_drift;
            local=std::max(local,time_stats.max_local_balance);
            if(!implicit_detail::finite({mass,local,interval_drift})||mass>1e-7||local>1e-7||interval_drift>1e-7)
                throw SolveFailure("Hybrid feedback conservation audit");
            for(std::size_t j=0;j<transport_.size();++j)transport_[j]+=a.net_ml[j];
            stats_.steps+=a.substeps;stats_.events+=a.events.size();
            stats_.mass_error=std::max({stats_.mass_error,mass,interval_drift});
            stats_.attempts+=time_stats.attempts;stats_.rejected+=time_stats.rejected;
            stats_.be+=time_stats.be;stats_.bdf2+=time_stats.bdf2;
            stats_.zero_area_be+=time_stats.zero_area_be;
            stats_.restarts+=time_stats.restarts+(c_.adaptive?std::size_t{1}:std::size_t{0});
            stats_.max_accepted_estimate=std::max(stats_.max_accepted_estimate,time_stats.max_accepted_estimate);
            stats_.local_error=std::max(stats_.local_error,local);
            events_.insert(events_.end(),a.events.begin(),a.events.end());
            if(tangent)tangent_step(*tangent,a);
            state_=a.state;
            // Only an actual scheduled boundary may fire the latch.
            // Coalesce numerically coincident controller/beat boundaries.
            if(tangent&&target<end&&(std::abs(target-control)<=eps||std::abs(target-beat)<=eps)
               &&(!feedback_.empty()||has_latched_))tangent->valid=false;
            if(has_latched_||has_rate_){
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
         transport_(cfg_.branches.size(),0.),hr_(cfg_.hr),initial_(net_->invariant(state_)){
        if(!implicit_detail::finite({c.control_dt,c.max_dt,c.root_tol})||
           !(c.max_dt>0&&c.control_dt>=c.max_dt&&c.control_dt<=1&&c.root_tol>0&&c.attempt_budget))
            throw std::invalid_argument("Invalid hybrid feedback controls");
        if(c.adaptive&&(!implicit_detail::finite({c.min_dt,c.relative,c.absolute_factor})||
            !(c.min_dt>0&&c.min_dt<=c.max_dt&&c.relative>0&&c.relative<1&&c.absolute_factor>0)))
            throw std::invalid_argument("Invalid adaptive hybrid feedback controls");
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
            }else if(b.kind==HybridEffector::heart_rate){
                if(b.target!="heart_rate"||b.lower<1.||b.upper>1000.)
                    throw std::invalid_argument("HR requires global heart_rate target and bounds within 1..1000 bpm");
                if(!cfg_.hearts.empty()||!cfg_.diaphragms.empty()||!cfg_.coronary.empty())
                    throw std::invalid_argument("Variable HR requires independent cosine/passive network");
                for(const auto& n:cfg_.nodes){
                    if(n.activation!=Activation::passive&&n.activation!=Activation::cosine&&
                       n.activation!=Activation::pressure&&n.activation!=Activation::junction)
                        throw std::invalid_argument("Variable HR does not support this activation: "+n.name);
                    if(n.activation==Activation::cosine&&
                       (n.start+n.rise+n.fall>60./cfg_.hr||n.s!=0||n.slope!=0||n.beta!=0||n.pactive!=0))
                        throw std::invalid_argument("Variable HR requires nonwrapping linear cosine storage: "+n.name);
                }
                neutral=cfg_.hr;has_rate_=true;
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
        identity_=configuration_identity();
        install_clock(*net_);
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
    double heart_rate()const{return hr_;}
    double cardiac_phase()const{
        if(has_rate_)return active_phase(time_s());
        const double cycles=time_s()*(cfg_.hr/60.);
        if(has_latched_)return std::clamp(cycles-static_cast<double>(beat_-1),0.,1.);
        return cycles-std::floor(cycles);
    }
    std::size_t beat_count()const{
        if(has_rate_||has_latched_)return beat_-1;
        const double cycles=std::floor(time_s()*(cfg_.hr/60.));
        if(!std::isfinite(cycles)||cycles>=std::ldexp(1.,std::numeric_limits<std::size_t>::digits))
            throw SolveFailure("Cardiac cycle counter overflow");
        return static_cast<std::size_t>(cycles);
    }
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
            if(b.b.kind==HybridEffector::unstressed_volume||b.b.kind==HybridEffector::heart_rate)
                throw std::invalid_argument("Absolute effector value is not a scale");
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
    // Periodic comparison needs the causal controller state, not only
    // its currently applied output. Relative queue times remove the
    // absolute-time origin without altering the stored delayed commands.
    struct PeriodicHistory {
        std::vector<std::size_t> queue_sizes;
        Vector times,values;
    };
    bool variable_rate()const{return has_rate_;}
    double variable_period_upper_bound_s()const{
        for(const auto& b:feedback_)if(b.b.kind==HybridEffector::heart_rate)return 60./b.b.lower;
        throw std::logic_error("No variable-HR binding");
    }
    // Stop at the requested increasing within-beat phase, OR at the next
    // controller tick, whichever happens first. Recompute the phase root
    // after each real HR update; never forecast the future controller.
    // phase==1 denotes the actual reset (sampled at phase zero afterwards).
    // Entire step remains transactional and uses the existing event driver.
    bool advance_phase_or_tick(double phase){
        if(!has_rate_||!std::isfinite(phase)||phase<=cardiac_phase()||phase>1.)
            throw std::invalid_argument("Invalid next cardiac phase");
        const double root=clock_time_+(phase-phase_anchor_)*60./hr_;
        const double control=static_cast<double>(tick_)*c_.control_dt;
        const bool coincident=std::abs(root-control)<=eps;
        const bool reached=root<=control||coincident;
        // At a roundoff-coincident interior phase, take the real control
        // boundary. At phase one retain the normal beat/tick tie policy.
        const double target=coincident&&phase<1.?control:std::min(root,control);
        if(!std::isfinite(target)||target<=time_s()||target>120)
            throw SolveFailure("Unrepresentable phase sampling boundary");
        auto candidate=clone();candidate->integrate(target);
        const auto old_beats=beat_count(),new_beats=candidate->beat_count();
        const auto old_ticks=stats_.ticks,new_ticks=candidate->stats_.ticks;
        if(new_ticks<old_ticks||new_ticks-old_ticks>1)
            throw SolveFailure("Phase sampler skipped a controller tick");
        if(reached){
            if(phase==1.){
                if(new_beats!=old_beats+1||std::abs(candidate->cardiac_phase())>1e-10)
                    throw SolveFailure("Phase sampler missed beat reset");
            }else if(new_beats!=old_beats||std::abs(candidate->cardiac_phase()-phase)>1e-10)
                throw SolveFailure("Phase sampling error");
        }else if(new_beats!=old_beats||new_ticks!=old_ticks+1)
            throw SolveFailure("Phase sampler missed controller tick");
        *this=std::move(*candidate);return reached;
    }
    double control_interval_s()const{return c_.control_dt;}
    double feedback_history_warmup_s()const{
        double t=0.;
        for(const auto& b:feedback_)if(b.b.delay>0)t=std::max(t,b.b.delay+c_.control_dt);
        return t;
    }
    PeriodicHistory periodic_history()const{
        PeriodicHistory result;
        result.times.push_back(static_cast<double>(tick_)*c_.control_dt-time_s());
        for(const auto& b:feedback_){
            const auto f=b.filter.snapshot();
            result.queue_sizes.push_back(f.pending.size());
            result.times.push_back(f.time-time_s());
            result.values.insert(result.values.end(),{b.filtered,b.observed,b.command,b.applied,f.value,f.target});
            for(const auto& p:f.pending){
                result.times.push_back(p.first-time_s());result.values.push_back(p.second);
            }
        }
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
    Vector advance_ports(double t,double h,const std::vector<std::string>& ports,const Vector& pa,Matrix* jacobian=nullptr){
        if(jacobian)jacobian->clear();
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
        std::optional<PortTangent> tangent;
        if(jacobian&&candidate->tangent_eligible(t+h))tangent=candidate->make_tangent(ports);
        candidate->integrate(t+h,tangent?&*tangent:nullptr);
        Vector inward(ports.size(),0.);
        for(std::size_t j=0;j<cfg_.branches.size();++j){
            const auto& b=cfg_.branches[j];const double dv=(candidate->transport_[j]-transport_[j])*ml_to_m3;
            for(std::size_t i=0;i<ports.size();++i)
                inward[i]+=((b.from==ports[i]?1.:0.)-(b.to==ports[i]?1.:0.))*dv;
        }
        if(!implicit_detail::finite(inward))throw SolveFailure("Nonfinite port volume");
        if(jacobian&&tangent&&tangent->valid)*jacobian=std::move(tangent->volume);
        *this=std::move(*candidate);return inward;
    }
    // Same-build restart at an accepted public boundary. All integrator
    // windows currently restart on public advance, so no hidden BDF history
    // is omitted. The payload is not a portable ABI or authentication.
    std::string checkpoint()const;
    void restore_checkpoint(const std::string&);
    static constexpr double pressure_pa_per_mmhg(){return pa_per_mmhg;}
private:
    std::string configuration_identity()const;
};
} // namespace eon::cardio::experimental
#include <eoncardio0d/experimental/hybrid_checkpoint.hpp>
