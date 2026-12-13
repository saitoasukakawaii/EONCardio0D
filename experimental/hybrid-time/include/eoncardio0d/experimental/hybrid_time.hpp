#pragma once
#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <optional>

namespace eon::cardio::experimental {

// Standalone opt-in time driver. No change to HybridNetwork::advance or the
// existing BE replay. Endpoint and midpoint guards are not a proof against
// unresolved multiple crossings inside a scan interval.
struct TimeControls {
    bool adaptive=false;
    double relative=1e-4, absolute_factor=1e-6;
    double initial_dt=1e-3,min_dt=1e-8,max_dt=.01;
    double root_tol=1e-9;
    std::size_t max_attempts=2000000;
    unsigned max_halvings=8;
    NewtonOptions newton{};
    // A conservative external parameter remap can leave a seated leaflet
    // with an impending release. Admit only this initial state; accepted
    // steps must still pass the original mode-feasibility test.
    bool allow_initial_contact_release=false;
};
struct TimeStats {
    std::size_t attempts=0,rejected=0,be=0,bdf2=0,restarts=0,
        event_count=0,zero_area_be=0,newton_failures=0;
    double max_accepted_estimate=0,max_inventory_drift=0,max_local_balance=0,
        min_dt=std::numeric_limits<double>::infinity(),max_dt=0;
};
struct TimeAdvance {
    HybridNetwork::State state;
    Vector net_ml,forward_ml,reverse_ml;
    std::vector<HybridNetwork::Event> events;
    TimeStats stats;
};
class HybridTimeIntegrator {
    using State=HybridNetwork::State;
    using Advance=HybridNetwork::Advance;
    const HybridNetwork& net_;
    TimeControls c_;
    State current_;
    std::optional<State> older_;
    Vector previous_net_,previous_forward_,previous_reverse_;
    Vector total_net_,total_forward_,total_reverse_;
    double proposed_,inventory0_;
    bool zero_area_=false;
    TimeFunction activation_time_;
    TimeStats stats_;

    struct Coeff {double a,c;};
    static Coeff coeff(double h,double hp){
        const double ratio=h/hp;
        if(!(std::isfinite(ratio)&&ratio>0&&ratio<=2))throw std::invalid_argument("BDF step ratio");
        return {(1+2*ratio)/(1+ratio),ratio*ratio/(1+ratio)};
    }
    static int sign(double v) {
        // Guard classification only; no pressure/flow law is clipped.
        return v>1e-10?1:v< -1e-10?-1:0;
    }
    std::vector<int> signature(const State& s)const{
        const auto& x=s.value.x;
        std::vector<int> key;
        for(auto m:s.modes)key.push_back(static_cast<int>(m));
        for(const auto& e:net_.cfg_.branches){
            const auto q=net_.dof("Q_"+canonical_branch(e.name));
            const auto a=net_.dof("P_"+e.from),b=net_.dof("P_"+e.to);
            key.push_back(sign(x[q])); // forward/reverse transport is nonsmooth
            if((e.valve&&e.l==0)||e.cq>0||e.dynamic_valve)
                key.push_back(sign(x[a]-x[b]));
            if(e.valve&&e.l>0)key.push_back(x[q]>1e-10?1:0);
            if(e.bed)key.push_back(sign(x[a]-e.bed->pext-e.bed->pzf));
        }
        return key;
    }
    // A known activation knot is another history break, even if the
    // pressure and flow signs do not change. We do not smooth the waveform.
    bool clock_knot(double t0,double t1)const{
        if(activation_time_){t0=activation_time_(t0);t1=activation_time_(t1);}
        const double T=60/net_.cfg_.hr;
        const auto crosses=[&](double offset){
            const auto index=[&](double t){return std::floor((t-offset)/T+1e-12);};
            return index(t0)!=index(t1);
        };
        for(const auto& n:net_.cfg_.nodes){
            if(n.ea==0&&n.pactive==0)continue;
            switch(n.activation){
                case Activation::cosine:
                    if(crosses(n.start)||crosses(n.start+n.rise)||crosses(n.start+n.rise+n.fall))return true;
                    break;
                case Activation::two_hill:case Activation::mynard:
                    if(crosses(n.start))return true;
                    break;
                case Activation::atrium:{
                    const double tv=.714*(-.33*T*T+.69*T+.029),ta=.6*tv;
                    if(crosses(T-ta-.05)||crosses(T+ta-.05))return true;
                    break;
                }
                case Activation::ventricle:{
                    const double tv=.714*(-.33*T*T+.69*T+.029);
                    if(crosses(0)||crosses(tv))return true;
                    break;
                }
                default:break;
            }
        }
        return false;
    }
    bool feasible(const State& s,bool initial_release=false)const{
        const auto& x=s.value.x;
        for(const auto& z:net_.diodes_)if(x[z.q]<-1e-8)return false;
        for(const auto& m:net_.mynard_)if(x[m.z]<-1e-12||x[m.z]>1+1e-12)return false;
        for(std::size_t i=0;i<net_.leaves_.size();++i){
            const auto& l=net_.leaves_[i];const auto m=s.modes[i];
            const double angle=x[l.theta],w=x[l.w],a=HybridNetwork::acceleration(l,x);
            if(angle<l.e.min_angle||angle>l.e.stop)return false;
            if(m==HybridNetwork::Mode::free&&
                ((angle==l.e.min_angle&&w<0)||(angle==l.e.stop&&w>0)))return false;
            if(m==HybridNetwork::Mode::lower&&(std::abs(w)>1e-8||(!initial_release&&a>0)))return false;
            if(m==HybridNetwork::Mode::upper&&(std::abs(w)>1e-8||(!initial_release&&a<0)))return false;
        }
        for(const auto& n:net_.cfg_.nodes)if(n.slope!=0&&n.s+n.slope*x[net_.dof("P_"+n.name)]< -1e-12)return false;
        return implicit_detail::finite(x);
    }
    // Rate-coordinate BDF2: exact derivative unknown avoids cancellation
    // of nearly equal volumes. F_x + (a/h) F_xdot columns are transformed
    // by h/a for differential variables only.
    State bdf(const State& previous,const State& older,double t)const{
        using namespace implicit_detail;
        const double h=t-previous.value.time_s,hp=previous.value.time_s-older.value.time_s;
        const auto k=coeff(h,hp);
        const auto sys=net_.system(previous.modes,false,&previous.value);
        validate(sys,c_.newton);state_dimensions(sys,previous.value);state_dimensions(sys,older.value);
        const auto n=sys.differential.size();
        Vector guess=previous.value.x;
        for(std::size_t i=0;i<n;++i)if(sys.differential[i])guess[i]=previous.value.xdot[i];
        const auto unpack=[&](const Vector& z){
            Vector x=z,d(n,0);
            for(std::size_t i=0;i<n;++i)if(sys.differential[i]){
                d[i]=z[i];
                x[i]=previous.value.x[i]+(h*z[i]-k.c*(older.value.x[i]-previous.value.x[i]))/k.a;
            }
            return std::make_pair(std::move(x),std::move(d));
        };
        const auto f=[&](const Vector& z){auto a=unpack(z);return scaled(sys,t,a.first,a.second);};
        Derivative jac=[&](const Vector& z){
            const auto a=unpack(z);auto j=sys.jacobian(t,a.first,a.second,k.a/h);
            for(std::size_t i=0;i<n;++i)for(std::size_t v=0;v<n;++v)
                j[i][v]*=(sys.differential[v]?h/k.a:1.)/sys.residual_scale[i];
            return j;
        };
        const auto root=newton(std::move(guess),f,jac,c_.newton);
        auto a=unpack(root.value);
        return {{t,std::move(a.first),std::move(a.second),root.error,root.iterations,2},previous.modes};
    }
    Advance bdf_transport(State v,double t)const{
        const double h=t-current_.value.time_s;
        const auto k=coeff(h,current_.value.time_s-older_->value.time_s);
        Advance z;z.state=std::move(v);z.substeps=1;z.iterations=z.state.value.iterations;
        z.scaled_error=z.state.value.scaled_residual;
        const auto n=net_.cfg_.branches.size();
        z.net_ml.resize(n);z.forward_ml.resize(n);z.reverse_ml.resize(n);
        for(std::size_t j=0;j<n;++j){
            const auto q=z.state.value.x[net_.dof("Q_"+canonical_branch(net_.cfg_.branches[j].name))];
            // D_BDF I = Q, applied consistently to net, positive and
            // negative transport. Increment recurrence preserves incidence.
            z.forward_ml[j]=(h*std::max(q,0.)+k.c*previous_forward_[j])/k.a;
            z.reverse_ml[j]=(h*std::max(-q,0.)+k.c*previous_reverse_[j])/k.a;
            z.net_ml[j]=(h*q+k.c*previous_net_[j])/k.a;
        }
        return z;
    }
    double scale(const std::string& n)const{
        if(n.rfind("KG_m_s_",0)==0)return .1;
        if(n.rfind("KG_m_",0)==0)return .001;
        if(n.rfind("Omega_rad_s_",0)==0)return 10.;
        if(n.rfind("Theta_rad_",0)==0||n.rfind("zeta_",0)==0)return .1;
        if(n.rfind("Q_",0)==0)return 10.;
        if(n.rfind("V_",0)==0)return 10.;
        if(n.rfind("P_",0)==0||n.rfind("Ppc_",0)==0)return 1.;
        return 1.;
    }
    double estimate(const State& a,const State& b)const{
        if(a.modes!=b.modes)return std::numeric_limits<double>::infinity();
        double e=0;
        for(std::size_t i=0;i<a.value.x.size();++i){
            const double x=a.value.x[i],y=b.value.x[i],z=current_.value.x[i];
            const double denom=c_.absolute_factor*scale(net_.names_[i])+c_.relative*std::max({std::abs(x),std::abs(y),std::abs(z)});
            e=std::max(e,std::abs(x-y)/denom);
        }
        return e;
    }
    bool clean(const State& from,const Advance& z)const{
        return z.substeps==1&&z.events.empty()&&signature(from)==signature(z.state)&&
            !clock_knot(from.value.time_s,z.state.value.time_s);
    }
    struct Audit {double h,local,drift;};
    Audit inspect(const Advance& z,const State& before)const{
        const double h=z.state.value.time_s-before.value.time_s;
        if(!(h>0)||!feasible(z.state))throw SolveFailure("Unacceptable time state");
        double local=0;
        for(const auto& n:net_.cfg_.nodes){
            if(n.activation==Activation::junction||n.activation==Activation::pressure)continue;
            double v=0;
            for(std::size_t j=0;j<net_.cfg_.branches.size();++j){
                const auto& e=net_.cfg_.branches[j];
                v+=((e.to==n.name?1.:0.)-(e.from==n.name?1.:0.))*z.net_ml[j];
            }
            for(const auto& d:net_.cfg_.diaphragms){
                const auto k=net_.dof("KG_m_"+d.name);
                v+=((d.ventricle==n.name?1.:0.)-(d.atrium==n.name?1.:0.))*
                    1e6*d.area*(z.state.value.x[k]-before.value.x[k]);
            }
            const auto k=net_.dof("V_"+n.name);
            local=std::max(local,std::abs(z.state.value.x[k]-before.value.x[k]-v));
        }
        const double drift=std::abs(net_.invariant(z.state)-inventory0_);
        if(local>1e-7||drift>1e-7)throw SolveFailure("Time integration conservation audit");
        for(std::size_t i=0;i<z.net_ml.size();++i){
            if(z.forward_ml[i]<0||z.reverse_ml[i]<0||
               std::abs(z.forward_ml[i]-z.reverse_ml[i]-z.net_ml[i])>1e-8)
                throw SolveFailure("Signed transport mismatch");
        }
        return {h,local,drift};
    }
    void add(const Advance& z,const Audit& audit,bool second_order){
        for(std::size_t i=0;i<z.net_ml.size();++i){
            total_net_[i]+=z.net_ml[i];total_forward_[i]+=z.forward_ml[i];total_reverse_[i]+=z.reverse_ml[i];
        }
        stats_.max_local_balance=std::max(stats_.max_local_balance,audit.local);
        stats_.max_inventory_drift=std::max(stats_.max_inventory_drift,audit.drift);
        stats_.min_dt=std::min(stats_.min_dt,audit.h);stats_.max_dt=std::max(stats_.max_dt,audit.h);
        stats_.event_count+=z.events.size();
        if(second_order)++stats_.bdf2;
        else {stats_.be+=z.substeps;if(zero_area_)stats_.zero_area_be+=z.substeps;}
    }
    void set_history(const State& old,const Advance& z,bool valid){
        if(valid){older_=old;previous_net_=z.net_ml;previous_forward_=z.forward_ml;previous_reverse_=z.reverse_ml;}
        else {older_.reset();++stats_.restarts;}
    }
public:
    // Optional clock is used solely for activation-knot detection. The
    // residual must already use the same immutable nominal-age mapping.
    HybridTimeIntegrator(const HybridNetwork& net,const State& initial,TimeControls c={},TimeFunction activation_time={})
        :net_(net),c_(c),current_(initial),proposed_(c.initial_dt),inventory0_(net.invariant(initial)),
         activation_time_(std::move(activation_time)){
        if(!implicit_detail::finite({c.relative,c.absolute_factor,c.initial_dt,c.min_dt,c.max_dt,c.root_tol})||
           !(c.relative>0&&c.absolute_factor>0&&c.min_dt>0&&c.initial_dt>=c.min_dt&&c.max_dt>=c.initial_dt&&c.root_tol>0)||
           !c.max_attempts||c.max_halvings>20)
            throw std::invalid_argument("Invalid time controls");
        for(const auto& m:net_.mynard_)if(m.e.dynamic_valve->amin==0)zero_area_=true;
        implicit_detail::state_dimensions(net_.model_,initial.value);
        if(initial.modes.size()!=net_.leaves_.size())throw std::invalid_argument("Invalid mode state");
        if(!feasible(initial,c.allow_initial_contact_release))throw std::invalid_argument("Inadmissible initial state");
        const auto n=net_.cfg_.branches.size();
        total_net_.assign(n,0);total_forward_=total_reverse_=total_net_;
    }
    const State& state()const noexcept{return current_;}
    const TimeStats& stats()const noexcept{return stats_;}
    bool has_history()const noexcept{return bool(older_);}
    TimeAdvance advance(double end){
        if(!std::isfinite(end)||!(end>current_.value.time_s))throw std::invalid_argument("Invalid requested time");
        const auto start_net=total_net_,start_f=total_forward_,start_r=total_reverse_;
        std::vector<HybridNetwork::Event> events;
        while(current_.value.time_s<end){
            if(++stats_.attempts>c_.max_attempts)throw SolveFailure("Time attempt budget exceeded");
            const auto before=current_;
            const double remaining=end-before.value.time_s;
            const double t=remaining<=proposed_+8*std::numeric_limits<double>::epsilon()*std::max(1.,std::abs(end))
                ?end:before.value.time_s+proposed_;
            const double h=t-before.value.time_s;
            if(!(t>before.value.time_s))throw SolveFailure("Unrepresentable time step");
            const auto be=[&](const State& s,double until){
                return net_.advance(s,until,c_.root_tol,c_.max_halvings,c_.newton);
            };
            double error=0;bool use_bdf=false,history_ok=false;
            Advance z,first,last;
            bool two=false;
            try{
                const bool eligible=!zero_area_&&older_&&h<=2*(before.value.time_s-older_->value.time_s)&&
                    signature(*older_)==signature(before)&&!clock_knot(older_->value.time_s,t);
                if(eligible){
                    try{
                        auto trial=bdf(before,*older_,t);
                        if(feasible(trial)&&signature(trial)==signature(before)){
                            z=bdf_transport(std::move(trial),t);
                            if(c_.adaptive){
                                const auto ref=be(before,t);
                                if(clean(before,ref)){error=estimate(z.state,ref.state);use_bdf=true;}
                            }else use_bdf=true;
                        }
                    }catch(const SolveFailure&){++stats_.newton_failures;}
                }
                if(!use_bdf){
                    // Ineligible/high-order active-set change: restart on
                    // the existing event-aware BE path. In adaptive mode,
                    // compare one BE interval to two BE half intervals.
                    if(c_.adaptive){
                        const auto full=be(before,t);
                        const double mid=before.value.time_s+(t-before.value.time_s)/2;
                        if(!(mid>before.value.time_s&&mid<t))throw SolveFailure("Unrepresentable half step");
                        first=be(before,mid);last=be(first.state,t);
                        error=estimate(full.state,last.state);
                        history_ok=!zero_area_&&clean(before,first)&&clean(first.state,last);
                        two=true;
                    }else{
                        z=be(before,t);history_ok=!zero_area_&&clean(before,z);
                    }
                }
            }catch(const SolveFailure&){
                ++stats_.newton_failures;++stats_.rejected;
                if(h<=c_.min_dt||h/2<c_.min_dt)throw;
                proposed_=std::max(c_.min_dt,h/2);older_.reset();++stats_.restarts;continue;
            }
            if(c_.adaptive&&!(std::isfinite(error)&&error<=1)){
                ++stats_.rejected;
                if(h<=c_.min_dt||h/2<c_.min_dt)throw SolveFailure("Local error exceeds tolerance at minimum step");
                const double factor=std::isfinite(error)?std::clamp(.8/std::sqrt(error),.2,.5):.5;
                proposed_=std::max(c_.min_dt,h*factor);
                // Rollback all physical states, integrals and history.
                continue;
            }
            // Preflight BOTH accepted halves before mutating any integral.
            // Failed conservation/admissibility audits cannot partially commit.
            Audit left{},right{};
            try{
                left=inspect(two?first:z,before);
                if(two)right=inspect(last,first.state);
            }catch(const SolveFailure&){
                ++stats_.rejected;
                if(h<=c_.min_dt||h/2<c_.min_dt)throw;
                proposed_=std::max(c_.min_dt,h/2);older_.reset();++stats_.restarts;continue;
            }
            if(two){
                add(first,left,false);add(last,right,false);
                events.insert(events.end(),first.events.begin(),first.events.end());
                events.insert(events.end(),last.events.begin(),last.events.end());
                set_history(first.state,last,history_ok);current_=last.state;
            }else{
                add(z,left,use_bdf);
                events.insert(events.end(),z.events.begin(),z.events.end());
                set_history(before,z,use_bdf||history_ok);current_=z.state;
            }
            if(c_.adaptive){
                stats_.max_accepted_estimate=std::max(stats_.max_accepted_estimate,error);
                // BDF2-vs-BE and BE step doubling differences are O(h^2)
                // on smooth intervals. Conservative defect control, not an
                // exact BDF2 LTE estimator or a certified global bound.
                const double factor=error>0?std::clamp(.9/std::sqrt(error),.5,2.):2.;
                double next=h*factor;
                // After a two-half BE startup, the actual accepted history
                // interval is h/2, not h. Keep the next proposal admissible
                // for BDF2 instead of repeatedly growing into BE fallback.
                if(older_)next=std::min(next,1.95*(current_.value.time_s-older_->value.time_s));
                proposed_=std::clamp(next,c_.min_dt,c_.max_dt);
            }else proposed_=c_.initial_dt;
        }
        TimeAdvance z;z.state=current_;z.events=std::move(events);z.stats=stats_;
        for(std::size_t i=0;i<total_net_.size();++i){
            z.net_ml.push_back(total_net_[i]-start_net[i]);z.forward_ml.push_back(total_forward_[i]-start_f[i]);z.reverse_ml.push_back(total_reverse_[i]-start_r[i]);
        }
        return z;
    }
};
} // namespace eon::cardio::experimental
