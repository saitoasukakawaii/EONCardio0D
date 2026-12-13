#pragma once
#include <eoncardio0d/experimental/config_adapter.hpp>
#include <eoncardio0d/experimental/feedback.hpp>
#include <map>
#include <memory>
#include <set>

namespace eon::cardio::experimental::bound_feedback {

enum class Kind { heart_rate,resistance_scale,elastance_scale,unstressed_volume };
struct Binding {
    std::string name,sensor,target;
    Kind kind;
    double setpoint,filter_tau,gain,tau,delay,lower,upper;
};
enum class Integration { backward_euler, adaptive_trapezoid };
struct Controls {
    double control_dt=.01,max_dt=.001;
    std::size_t attempt_budget=2000000;
    NewtonOptions newton{};
    Integration integration=Integration::backward_euler;
    double min_dt=1e-7,relative=1e-6,absolute=1e-7;
};
struct Channel {
    std::string name;
    double filtered,observed,command,applied;
};
struct Stats {
    std::size_t steps=0,ticks=0,beats=0;
    double mass_error=0,local_error=0,reset_volume_error=0,beat_pressure_jump=0;
    std::size_t rejected=0,attempts=0;
    double max_accepted_defect=0;
};

// Named bindings for the explicitly supported residual-network subset.
// No topology mutation, no arbitrary application of CVSim region gains.
// Feedback history is updated only on the fixed physical-time sampling grid.
class Network {
    struct Control {
        Binding b;
        std::size_t target_index,sensor_index;
        double baseline,filtered,observed,command,applied;
        DelayedFirstOrder filter;
        Control(Binding binding,std::size_t target,std::size_t sensor,double base,double p)
            :b(std::move(binding)),target_index(target),sensor_index(sensor),baseline(base),
             filtered(p),observed(p),command(base),applied(base),
             filter(0,base,base,b.tau,b.delay,b.lower,b.upper){}
    };
    Config cfg_;
    Controls c_;
    std::unique_ptr<ResidualNetwork> model_;
    ResidualSystem system_;
    ImplicitState state_;
    std::vector<Control> controls_;
    Vector cumulative_;
    double nominal_,hr_,phase_=0,initial_=0,next_tick_;
    std::size_t tick_=1;
    Stats stats_;
    std::vector<double> beat_events_;
    bool faulted_=false;
    double suggested_dt_=0;

    static constexpr double eps=2e-12;
    void usable()const{if(faulted_)throw std::logic_error("Discard faulted feedback session");}
    double setting(Kind k,std::size_t idx,double fallback)const{
        for(const auto& x:controls_)if(x.b.kind==k&&x.target_index==idx)return x.applied;
        return fallback;
    }
    ResidualNetwork build(double time,double phase,double hr)const{
        std::vector<ResidualNode> nodes;std::vector<ResidualBranch> branches;
        for(std::size_t i=0;i<cfg_.nodes.size();++i){
            const auto& n=cfg_.nodes[i];
            ResidualNode z;z.name=n.name;z.initial_volume=n.vinit;
            z.unstressed_volume=setting(Kind::unstressed_volume,i,n.v0);
            z.external_pressure=constant(n.pext);z.supply=constant(n.qsource);
            if(n.activation==Activation::pressure)z.kind=NodeKind::pressure;
            else if(n.activation==Activation::junction)z.kind=NodeKind::junction;
            else{
                const auto a=activation_function(n,cfg_.hr);
                const double ea=n.ea*setting(Kind::elastance_scale,i,1.);
                const double ep=n.ep,T=nominal_;
                z.elastance=[a,ea,ep,T,time,phase,hr](double t){
                    // Shape defined on the nominal beat; HR warps its
                    // time continuously without resetting phase.
                    const double q=phase+(t-time)*hr/60.;
                    return ep+ea*a(T*q);
                };
            }
            nodes.push_back(std::move(z));
        }
        for(std::size_t i=0;i<cfg_.branches.size();++i){
            const auto& b=cfg_.branches[i];ResidualBranch z;z.name=canonical_branch(b.name);z.from=b.from;z.to=b.to;
            z.r=b.r*setting(Kind::resistance_scale,i,1.);z.l=b.l;z.k=b.k;
            z.initial_flow=b.qinit;z.diode=b.valve;branches.push_back(std::move(z));
        }
        return ResidualNetwork(std::move(nodes),std::move(branches));
    }
    static void exact_state(const ResidualSystem& sys,const ImplicitState& old,const ImplicitState& now){
        for(std::size_t i=0;i<sys.differential.size();++i)
            if(sys.differential[i]&&old.x[i]!=now.x[i])
                throw SolveFailure("Feedback remap changed conserved differential coordinate");
    }
    void rebuild(bool beat){
        auto candidate=std::make_unique<ResidualNetwork>(build(state_.time_s,phase_,hr_));
        if(candidate->names()!=model_->names())throw std::logic_error("Feedback changed topology");
        auto sys=candidate->system();
        if(sys.differential!=system_.differential)throw std::logic_error("Feedback changed state partition");
        auto next=consistent_initial(sys,state_.time_s,state_.x,state_.xdot,c_.newton);
        exact_state(sys,state_,next);
        for(const auto& n:cfg_.nodes)if(n.activation!=Activation::junction&&n.activation!=Activation::pressure){
            const auto i=model_->dof("V_"+n.name);
            stats_.reset_volume_error=std::max(stats_.reset_volume_error,std::abs(next.x[i]-state_.x[i]));
            if(beat&&n.activation==Activation::cosine){
                const auto p=model_->dof("P_"+n.name);
                const double jump=std::abs(next.x[p]-state_.x[p]);
                stats_.beat_pressure_jump=std::max(stats_.beat_pressure_jump,jump);
                if(jump>1e-7)throw SolveFailure("Relaxed-beat latch is discontinuous");
            }
        }
        state_=std::move(next);model_=std::move(candidate);system_=std::move(sys);
    }
    // Rate coordinates: differential unknowns are rates, not the
    // subtraction of nearly equal absolute volume states / a small h.
    ImplicitState step(double t)const{
        using namespace implicit_detail;
        const double h=t-state_.time_s;const auto n=state_.x.size();
        Vector guess=state_.x;
        for(std::size_t i=0;i<n;++i)if(system_.differential[i])guess[i]=state_.xdot[i];
        const auto unpack=[&](const Vector& z){
            Vector x=z,d(n,0);
            for(std::size_t i=0;i<n;++i)if(system_.differential[i]){
                d[i]=z[i];x[i]=state_.x[i]+h*d[i];
            }
            return std::make_pair(std::move(x),std::move(d));
        };
        const auto f=[&](const Vector& z){auto v=unpack(z);return scaled(system_,t,v.first,v.second);};
        Derivative jac=[&](const Vector& z){
            auto v=unpack(z);auto j=system_.jacobian(t,v.first,v.second,1/h);
            for(std::size_t i=0;i<n;++i)for(std::size_t k=0;k<n;++k)
                j[i][k]*=(system_.differential[k]?h:1.)/system_.residual_scale[i];
            return j;
        };
        const auto x=newton(std::move(guess),f,jac,c_.newton);auto v=unpack(x.value);
        return {t,std::move(v.first),std::move(v.second),x.error,x.iterations,1};
    }
    void accept(double t){
        const double h=t-state_.time_s;
        auto s=step(t);
        Vector dq(cfg_.branches.size());
        for(std::size_t j=0;j<cfg_.branches.size();++j)
            dq[j]=h*s.x[model_->dof("Q_"+canonical_branch(cfg_.branches[j].name))];
        double local=0;
        for(const auto& n:cfg_.nodes)if(n.activation!=Activation::pressure&&n.activation!=Activation::junction){
            const auto i=model_->dof("V_"+n.name);double net=0;
            for(std::size_t j=0;j<cfg_.branches.size();++j){
                const auto& b=cfg_.branches[j];
                net+=((b.to==n.name?1.:0.)-(b.from==n.name?1.:0.))*dq[j];
            }
            local=std::max(local,std::abs(s.x[i]-state_.x[i]-net));
        }
        const double mass=std::abs(model_->inventory(s)-model_->external_volume(s)-initial_);
        if(mass>1e-7||local>1e-8)throw SolveFailure("Feedback transport audit");
        for(std::size_t j=0;j<dq.size();++j)cumulative_[j]+=dq[j];
        phase_+=h*hr_/60;state_=std::move(s);
        ++stats_.steps;stats_.mass_error=std::max(stats_.mass_error,mass);stats_.local_error=std::max(stats_.local_error,local);
    }
    // Trapezoidal rate coordinates for an index-1 DAE. The endpoint
    // equations are exact Newton residuals, and old rates are consistent
    // after each controller/phase reset. No multistep history crosses a jump.
    ImplicitState trapezoid(const ImplicitState& old,double t)const{
        using namespace implicit_detail;
        const double half=(t-old.time_s)*.5;
        if(!(half>0))throw SolveFailure("Unrepresentable trapezoid interval");
        const auto n=old.x.size();Vector guess=old.x;
        for(std::size_t i=0;i<n;++i)if(system_.differential[i])guess[i]=old.xdot[i];
        const auto unpack=[&](const Vector& z){
            Vector x=z,d(n,0);
            for(std::size_t i=0;i<n;++i)if(system_.differential[i]){
                d[i]=z[i];x[i]=old.x[i]+half*(old.xdot[i]+d[i]);
            }
            return std::make_pair(std::move(x),std::move(d));
        };
        const auto f=[&](const Vector& z){auto v=unpack(z);return scaled(system_,t,v.first,v.second);};
        const Derivative jac=[&](const Vector& z){
            auto v=unpack(z);auto j=system_.jacobian(t,v.first,v.second,1/half);
            for(std::size_t i=0;i<n;++i)for(std::size_t k=0;k<n;++k)
                j[i][k]*=(system_.differential[k]?half:1.)/system_.residual_scale[i];
            return j;
        };
        const auto root=newton(std::move(guess),f,jac,c_.newton);auto v=unpack(root.value);
        return {t,std::move(v.first),std::move(v.second),root.error,root.iterations,2};
    }
    struct Trial {
        ImplicitState middle,end;
        Vector dq;
        double defect=0,mass=0,local=0;
    };
    Trial adaptive_trial(double t)const{
        const double mid=state_.time_s+(t-state_.time_s)*.5;
        if(!(mid>state_.time_s&&mid<t))throw SolveFailure("Unrepresentable adaptive midpoint");
        const auto coarse=trapezoid(state_,t);
        Trial z;z.middle=trapezoid(state_,mid);z.end=trapezoid(z.middle,t);
        // Compare physical coordinates incl. algebraic pressures/flows.
        // No Richardson extrapolation: accept the two conservative half steps.
        // Use the full difference (rather than /3) as a guarded defect
        // indicator across possible static-diode nonsmoothness.
        for(std::size_t i=0;i<coarse.x.size();++i){
            const double scale=c_.absolute+c_.relative*std::max({std::abs(state_.x[i]),std::abs(z.end.x[i]),std::abs(coarse.x[i])});
            z.defect=std::max(z.defect,std::abs(z.end.x[i]-coarse.x[i])/scale);
        }
        z.dq.assign(cfg_.branches.size(),0.);
        const auto audit=[&](const ImplicitState& a,const ImplicitState& b){
            Vector transport(cfg_.branches.size());
            const double h=b.time_s-a.time_s;
            for(std::size_t j=0;j<cfg_.branches.size();++j){
                const auto q=model_->dof("Q_"+canonical_branch(cfg_.branches[j].name));
                transport[j]=.5*h*(a.x[q]+b.x[q]);z.dq[j]+=transport[j];
            }
            for(const auto& n:cfg_.nodes)if(n.activation!=Activation::pressure&&n.activation!=Activation::junction){
                const auto v=model_->dof("V_"+n.name);double net=0.;
                for(std::size_t j=0;j<cfg_.branches.size();++j){
                    const auto& edge=cfg_.branches[j];
                    net+=((edge.to==n.name?1.:0.)-(edge.from==n.name?1.:0.))*transport[j];
                }
                z.local=std::max(z.local,std::abs(b.x[v]-a.x[v]-net));
            }
            z.mass=std::max(z.mass,std::abs(model_->inventory(b)-model_->external_volume(b)-initial_));
        };
        audit(state_,z.middle);audit(z.middle,z.end);
        if(!implicit_detail::finite({z.defect,z.mass,z.local})||!implicit_detail::finite(z.dq)||z.mass>1e-7||z.local>1e-8)
            throw SolveFailure("Adaptive feedback transport audit");
        return z;
    }
    void accept_adaptive(double boundary){
        // No controller histories, phase, cumulative flux or state mutate
        // until BOTH half steps and conservation/defect checks succeed.
        const double start=state_.time_s;
        double h=std::min({suggested_dt_,c_.max_dt,boundary-start});
        for(;;){
            if(stats_.attempts>=c_.attempt_budget)throw SolveFailure("Adaptive feedback attempt budget");
            const double end=boundary-start<=h+eps?boundary:start+h;
            if(!(end>start))throw SolveFailure("Unrepresentable adaptive step");
            ++stats_.attempts;
            double defect=std::numeric_limits<double>::infinity();
            try{
                auto z=adaptive_trial(end);defect=z.defect;
                if(defect<=1.){
                    for(std::size_t j=0;j<z.dq.size();++j)cumulative_[j]+=z.dq[j];
                    phase_+=(end-start)*hr_/60.;state_=std::move(z.end);
                    stats_.steps+=2;
                    stats_.mass_error=std::max(stats_.mass_error,z.mass);
                    stats_.local_error=std::max(stats_.local_error,z.local);
                    stats_.max_accepted_defect=std::max(stats_.max_accepted_defect,defect);
                    const double factor=defect>0?std::clamp(.9/std::cbrt(defect),.5,2.):2.;
                    suggested_dt_=std::clamp((end-start)*factor,c_.min_dt,c_.max_dt);
                    return;
                }
            }catch(const SolveFailure&){}
            ++stats_.rejected;
            // Never accept an over-tolerance step at the lower bound.
            const double floor=std::min(c_.min_dt,boundary-start);
            if(end-start<=floor*(1+1e-12))throw SolveFailure("Adaptive feedback minimum step exhausted");
            const double factor=std::isfinite(defect)?std::clamp(.8/std::cbrt(defect),.1,.5):.5;
            h=std::max(floor,(end-start)*factor);
        }
    }
    double activation_boundary(double boundary)const{
        const double now=state_.time_s;
        for(const auto& n:cfg_.nodes)if(n.activation==Activation::cosine){
            for(double age:{n.start,n.start+n.rise,n.start+n.rise+n.fall}){
                const double p=age/nominal_;
                if(p>phase_+eps){
                    const double t=now+(p-phase_)*60/hr_;
                    if(t>now+eps)boundary=std::min(boundary,t);
                }
            }
        }
        return boundary;
    }
    void sample_feedback(){
        // Read all sensors from one pre-update state. Integrate the
        // low-pass filter with the PREVIOUS pressure sample held over
        // the completed interval. New observations cannot act backwards.
        for(auto& x:controls_){
            x.filtered+=(-std::expm1(-c_.control_dt/x.b.filter_tau))*(x.observed-x.filtered);
            x.observed=state_.x[x.sensor_index];
            x.command=x.filter.advance(next_tick_,x.baseline+x.b.gain*(x.b.setpoint-x.filtered));
            if(x.b.kind!=Kind::elastance_scale)x.applied=x.command;
        }
        hr_=setting(Kind::heart_rate,0,cfg_.hr);
        ++stats_.ticks;++tick_;next_tick_=static_cast<double>(tick_)*c_.control_dt;
        rebuild(false);
    }
    void advance_impl(double target){
        while(state_.time_s<target){
            if(c_.integration==Integration::backward_euler&&stats_.steps>=c_.attempt_budget)throw SolveFailure("Feedback step budget");
            const double t=state_.time_s;
            const double beat=t+(1-phase_)*60/hr_;
            const double boundary=std::min({target,next_tick_,beat});
            if(c_.integration==Integration::adaptive_trapezoid)accept_adaptive(activation_boundary(boundary));
            else{
                const double end=boundary-t<=c_.max_dt+eps?boundary:t+c_.max_dt;
                if(!(end>t))throw SolveFailure("Unrepresentable feedback step");
                accept(end);
            }
            const double end=state_.time_s;
            const bool fire=std::abs(end-beat)<=eps,control=std::abs(end-next_tick_)<=eps;
            // At a simultaneous boundary latch the old command first.
            if(fire){
                phase_=0;
                for(auto& x:controls_)if(x.b.kind==Kind::elastance_scale)x.applied=x.command;
                ++stats_.beats;rebuild(true);
                beat_events_.push_back(state_.time_s);
            }
            if(control)sample_feedback();
        }
    }
public:
    Network(Config cfg,std::vector<Binding> bindings,Controls c={})
        :cfg_(std::move(cfg)),c_(c),nominal_(60/cfg_.hr),hr_(cfg_.hr),next_tick_(c.control_dt){
        if(!implicit_detail::finite({c.control_dt,c.max_dt,nominal_})||
           !(c.max_dt>0&&c.control_dt>=c.max_dt&&c.control_dt<=1&&nominal_>0&&c.attempt_budget))
            throw std::invalid_argument("Invalid feedback cadence");
        if(c.integration==Integration::adaptive_trapezoid&&
           (!implicit_detail::finite({c.min_dt,c.relative,c.absolute})||
            !(c.min_dt>0&&c.min_dt<=c.max_dt&&c.relative>0&&c.relative<1&&c.absolute>0)))
            throw std::invalid_argument("Invalid adaptive feedback controls");
        suggested_dt_=c.max_dt;
        // Run the existing adapter's compatibility and parameter checks.
        (void)from_config(cfg_);
        for(const auto& n:cfg_.nodes){
            if((n.activation!=Activation::passive&&n.activation!=Activation::cosine&&
                n.activation!=Activation::pressure&&n.activation!=Activation::junction)||
               n.s!=0||n.slope!=0||n.beta!=0||n.pactive!=0)
                throw std::invalid_argument("Feedback subset requires linear passive/cosine storage: "+n.name);
            if(n.activation==Activation::cosine&&n.start+n.rise+n.fall>nominal_+eps)
                throw std::invalid_argument("Cosine contraction must finish before phase reset: "+n.name);
        }
        model_=std::make_unique<ResidualNetwork>(build(0,0,hr_));system_=model_->system();
        state_=model_->initial(0,c_.newton);initial_=model_->inventory(state_);
        cumulative_.assign(cfg_.branches.size(),0);
        std::set<std::string> names;std::set<std::pair<Kind,std::size_t>> targets;
        for(auto b:bindings){
            if(b.name.empty()||!names.insert(b.name).second||
               !implicit_detail::finite({b.setpoint,b.filter_tau,b.gain,b.tau,b.delay,b.lower,b.upper})||
               !(b.filter_tau>0&&b.tau>0&&b.delay>=0&&b.upper>=b.lower))
                throw std::invalid_argument("Invalid feedback binding: "+b.name);
            std::size_t idx=0;double baseline=1;
            switch(b.kind){
            case Kind::heart_rate:
                if(b.target!="heart_rate")throw std::invalid_argument("Heart-rate target must be heart_rate");
                baseline=cfg_.hr;break;
            case Kind::resistance_scale:{
                auto it=std::find_if(cfg_.branches.begin(),cfg_.branches.end(),[&](const Branch& x){return canonical_branch(x.name)==b.target;});
                if(it==cfg_.branches.end()||it->r<=0)throw std::invalid_argument("Unknown/nonpositive resistance target: "+b.target);
                idx=static_cast<std::size_t>(it-cfg_.branches.begin());break;
            }
            case Kind::elastance_scale:case Kind::unstressed_volume:{
                auto it=std::find_if(cfg_.nodes.begin(),cfg_.nodes.end(),[&](const Node& n){return n.name==b.target;});
                if(it==cfg_.nodes.end())throw std::invalid_argument("Unknown storage target: "+b.target);
                idx=static_cast<std::size_t>(it-cfg_.nodes.begin());
                if(b.kind==Kind::elastance_scale){
                    if(it->activation!=Activation::cosine||it->ea<=0)throw std::invalid_argument("Elastance target requires active cosine chamber");
                }else{
                    if(it->activation!=Activation::passive)throw std::invalid_argument("V0 target requires passive storage");
                    baseline=it->v0;
                }
                break;
            }
            }
            if(!targets.emplace(b.kind,idx).second||!(b.lower<=baseline&&baseline<=b.upper)||
               (b.kind==Kind::unstressed_volume?b.lower<0:b.lower<=0))
                throw std::invalid_argument("Duplicate target or inadmissible effector bounds: "+b.name);
            const auto sensor=model_->dof("P_"+b.sensor);
            controls_.emplace_back(std::move(b),idx,sensor,baseline,state_.x[sensor]);
        }
        // Baseline commands equal the nominal configuration; no initial reset.
    }
    Network(const Network&)=delete;Network& operator=(const Network&)=delete;
    void advance(double target){
        usable();
        if(!std::isfinite(target)||target<=state_.time_s||target>120)
            throw std::invalid_argument("Invalid feedback output time");
        try{advance_impl(target);}catch(...){faulted_=true;throw;}
    }
    const ImplicitState& state()const{usable();return state_;}
    const std::vector<std::string>& names()const{usable();return model_->names();}
    const Vector& transport()const{usable();return cumulative_;}
    const Stats& stats()const{usable();return stats_;}
    // Exact accepted phase-reset times, not reconstructed from output samples.
    const std::vector<double>& beat_events()const{usable();return beat_events_;}
    double initial_inventory()const{return initial_;}
    double inventory()const{usable();return model_->inventory(state_);}
    double external_net()const{usable();return model_->external_volume(state_);}
    double hr()const{usable();return hr_;}
    double phase()const{usable();return phase_;}
    bool faulted()const{return faulted_;}
    std::vector<Channel> channels()const{
        usable();std::vector<Channel> out;
        for(const auto& x:controls_)out.push_back({x.b.name,x.filtered,x.observed,x.command,x.applied});
        return out;
    }
};
} // namespace eon::cardio::experimental::bound_feedback
