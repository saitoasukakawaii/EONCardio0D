#pragma once
#include <eoncardio0d/experimental/config_adapter.hpp>
#include <eoncardio0d/experimental/area_endpoint.hpp>
#include <eoncardio0d/experimental/cardiac_mechanics.hpp>
#include <eoncardio0d/experimental/coronary_mechanics.hpp>
#include <numeric>
#include <utility>

namespace eon::cardio::experimental {

// Additive extension: reuse the base network's storage, incidence and ledger
// equations. Replace only the selected constitutive rows, never the legacy
// production integrator or published input files.
class HybridNetwork {
    friend class HybridFeedbackNetwork; // conservative parameter and port remapping
    friend class HybridTimeIntegrator; // opt-in higher-order access; BE algorithm unchanged
    friend class HybridBETangent; // read-only native fixed-step residual linearization
public:
    explicit HybridNetwork(const Config& cfg)
        : cfg_(cfg),base_(from_config(base_config(cfg))),model_(base_.system()),
          names_(base_.names()),mechanics_(cfg_,base_,[this](const std::string& name,bool differential,double scale){
              return append(name,scale,differential);
          }),coronary_(cfg_,[this](const std::string& name){return dof(name);},
             [this](const std::string& name){return append(name,100.,false);}) {
        for(const auto& e:cfg_.branches) {
            const auto q=base_.dof("Q_"+canonical_branch(e.name));
            const auto a=base_.dof("P_"+e.from),b=base_.dof("P_"+e.to);
            if(e.bed)continue; // constitutive row is owned by cardiac_mechanics
            if(e.valve&&e.l>0) {
                if(!std::isfinite(e.qinit)||e.qinit<0)throw std::invalid_argument("Invalid inertial valve IC");
                diodes_.push_back({e,q,a,b});
            } else if(e.dynamic_valve) {
                const auto v=*e.dynamic_valve;
                if(!implicit_detail::finite({v.amax,v.amin,v.length,v.rho,v.kvo,v.kvc,v.zeta0,e.qinit})||
                   !(v.amin>=0&&v.amax>v.amin&&v.length>0&&v.rho>0&&v.kvo>0&&v.kvc>0&&v.zeta0>=0&&v.zeta0<=1)||
                   (v.amin==0&&v.zeta0==0&&e.qinit!=0))
                    throw std::invalid_argument("Invalid Mynard parameters or closed-area initial flow");
                const auto z=append("zeta_"+canonical_branch(e.name),1.);
                mynard_.push_back({e,q,a,b,z});
            } else if(e.cq>0) {
                if(!implicit_detail::finite({e.cq,e.kp,e.kf,e.kb,e.kv,e.min_angle,e.stop,e.reference})||
                   e.cq<=0||e.kp<0||e.kf<0||e.kb<0||e.kv<0||e.qinit!=0)
                    throw std::invalid_argument("Invalid orifice/leaflet");
                if(e.kp==0) {
                    if(e.kf!=0||e.kb!=0||e.kv!=0||e.min_angle!=0||e.stop!=0||e.reference!=0)
                        throw std::invalid_argument("Unexpected fixed-orifice coefficients");
                    orifices_.push_back({e,q,a,b});
                } else {
                    if(!(e.min_angle>=0&&e.stop>e.min_angle&&e.reference>=e.stop&&
                         e.reference<=1.570796326794897&&1-std::cos(e.reference)>0))
                        throw std::invalid_argument("Invalid leaflet stop");
                    auto th=append("Theta_rad_"+canonical_branch(e.name),1.);
                    auto w=append("Omega_rad_s_"+canonical_branch(e.name),1000.);
                    leaves_.push_back({e,q,a,b,th,w});
                }
            }
        }
    }
    enum class Mode { free, lower, upper };
    struct State {ImplicitState value;std::vector<Mode> modes;};
    struct Event {
        std::string branch,kind;
        double t,lo,hi,before,after;
    };
    struct Advance {
        State state;
        std::vector<Event> events;
        Vector net_ml,forward_ml,reverse_ml;
        std::size_t substeps=0,iterations=0;
        double mass_error=0,scaled_error=0;
    };
    const std::vector<std::string>& names()const noexcept{return names_;}
    std::size_t dof(const std::string& name)const {
        auto it=std::find(names_.begin(),names_.end(),name);
        if(it==names_.end())throw std::invalid_argument("Unknown hybrid DOF: "+name);
        return static_cast<std::size_t>(it-names_.begin());
    }
    double inventory(const State& s)const{return base_.inventory(s.value);}
    double exchange(const State& s)const{return base_.external_volume(s.value);}
    double invariant(const State& s)const{return inventory(s)-exchange(s);}
    State initial(double t=0,const NewtonOptions& o={})const {
        Vector x(names_.size(),0),d(names_.size(),0);
        for(const auto& n:cfg_.nodes) {
            const auto p=dof("P_"+n.name);
            x[p]=n.pext;
            if(n.activation!=Activation::junction&&n.activation!=Activation::pressure){
                x[dof("V_"+n.name)]=n.vinit;
                const double E=n.ep+n.ea*activation_function(mechanical_base_node(n),cfg_.hr)(t);
                const double v=n.vinit-n.v0;
                x[p]+=n.beta==0?E*v:-std::log1p(-n.beta*E*v)/n.beta;
            }
        }
        for(const auto& e:cfg_.branches)x[dof("Q_"+canonical_branch(e.name))]=e.qinit;
        for(const auto& m:mynard_)x[m.z]=m.e.dynamic_valve->zeta0;
        mechanics_.initial_guess(x,t);
        if(!cfg_.coronary.empty())coronary_.initial_guess(x);
        std::vector<Mode> modes(leaves_.size(),Mode::lower);
        for(const auto& l:leaves_)x[l.theta]=l.e.min_angle;
        auto s=State{consistent_initial(system(modes,true),t,x,d,o),modes};
        for(std::size_t i=0;i<leaves_.size();++i)
            if(acceleration(leaves_[i],s.value.x)>0)s.modes[i]=Mode::free;
        if(s.modes!=modes)s.value=consistent_initial(system(s.modes,true),t,s.value.x,s.value.xdot,o);
        return s;
    }

    // BE step with complementarity for inertial diodes and mode-consistent
    // leaflet integration. Localize the first bracketed leaflet event using
    // whole-network trial solves from the same accepted state. No claim of
    // hidden-event detection inside an endpoint scan or higher-order contact.
    Advance advance(const State& previous,double end,double root_tol=1e-9,
                    unsigned max_halvings=8,const NewtonOptions& o={})const {
        if(!std::isfinite(end)||!(end>previous.value.time_s)||!(root_tol>0&&std::isfinite(root_tol))||
           max_halvings>20||previous.modes.size()!=leaves_.size())
            throw std::invalid_argument("Invalid hybrid advance");
        implicit_detail::state_dimensions(system(previous.modes,false),previous.value);
        Advance out;out.state=previous;
        out.net_ml.assign(cfg_.branches.size(),0);out.forward_ml=out.net_ml;out.reverse_ml=out.net_ml;
        const double inventory0=invariant(previous);
        auto audit=[&](){
            const auto& s=out.state;
            for(const auto& z:diodes_)
                if(s.value.x[z.q]<-1e-8)throw SolveFailure("Negative inertial valve flow");
            for(const auto& m:mynard_) {
                if(s.value.x[m.z]<-1e-12||s.value.x[m.z]>1+1e-12)throw SolveFailure("Mynard opening outside bounds");
                if(m.e.dynamic_valve->amin==0&&s.value.x[m.z]<=0&&std::abs(s.value.x[m.q])>1e-10)
                    throw SolveFailure("Nonzero flow at zero area");
            }
            for(std::size_t i=0;i<leaves_.size();++i) {
                const auto& l=leaves_[i];const auto angle=s.value.x[l.theta],w=s.value.x[l.w];
                if(angle<l.e.min_angle-1e-8||angle>l.e.stop+1e-8||
                   (s.modes[i]!=Mode::free&&std::abs(w)>1e-7))throw SolveFailure("Invalid accepted leaflet contact");
            }
            for(const auto& n:cfg_.nodes)
                if(n.slope!=0&&n.s+n.slope*s.value.x[dof("P_"+n.name)]< -1e-12)
                    throw SolveFailure("Negative effective viscosity");
            out.mass_error=std::max(out.mass_error,std::abs(invariant(s)-inventory0));
            out.scaled_error=std::max(out.scaled_error,s.value.scaled_residual);
        };
        auto accept=[&](ImplicitState v) {
            const double h=v.time_s-out.state.value.time_s;
            if(!(h>0))throw SolveFailure("Nonincreasing accepted step");
            for(std::size_t j=0;j<cfg_.branches.size();++j) {
                const double q=v.x[dof("Q_"+canonical_branch(cfg_.branches[j].name))];
                out.net_ml[j]+=h*q;out.forward_ml[j]+=h*std::max(q,0.);
                out.reverse_ml[j]+=h*std::max(-q,0.);
            }
            ++out.substeps;out.iterations+=v.iterations;
            out.state.value=std::move(v);
        };
        // Detect and handle active changes at current time, including a
        // contact that opens as a consequence of algebraic pressure reset.
        auto reset=[&](std::size_t i,Mode mode,double lo,double hi,ImplicitState event_state){
            const auto& l=leaves_[i];
            auto& v=out.state.value;
            const double w=event_state.x[l.w];
            const auto old=out.state.modes[i];
            std::string kind;
            if(mode==Mode::free)kind=old==Mode::lower?"lower_release":"upper_release";
            else kind=mode==Mode::lower?"lower_impact":"upper_impact";
            if(mode!=Mode::free){
                v.x[l.theta]=mode==Mode::lower?l.e.min_angle:l.e.stop;
                v.x[l.w]=0;
            }
            out.state.modes[i]=mode;
            v=consistent_initial(system(out.state.modes,true),v.time_s,v.x,v.xdot,o);
            out.events.push_back({l.e.name,kind,v.time_s,lo,hi,w,v.x[l.w]});
            if(out.events.size()>256)throw SolveFailure("Too many leaflet events in one requested step");
        };
        while(out.state.value.time_s<end) {
            bool changed=false;
            for(std::size_t i=0;i<leaves_.size();++i) {
                const auto& l=leaves_[i];const auto& x=out.state.value.x;
                const auto mode=out.state.modes[i];
                if((mode==Mode::lower&&acceleration(l,x)>0)||(mode==Mode::upper&&acceleration(l,x)<0)){
                    const double t=out.state.value.time_s;
                    reset(i,Mode::free,t,t,out.state.value);changed=true;
                }
            }
            if(changed)continue;
            const auto old=out.state.value;
            const auto modes=out.state.modes;
            const auto sys=system(modes,false,&old);
            double target=end;unsigned halvings=0;
            ImplicitState trial;
            while(true){
                try{trial=rate_step(sys,target,old,o);break;}
                catch(const SolveFailure&){
                    if(halvings++>=max_halvings)throw;
                    target=old.time_s+(target-old.time_s)/2;
                    if(!(target>old.time_s))throw;
                }
            }
            std::size_t best=leaves_.size();Mode next_mode=Mode::free;
            double earliest=target,bracket_left=old.time_s;
            auto test=[&](std::size_t i,Mode mode,const ImplicitState& v){
                const auto& l=leaves_[i];
                if(mode==Mode::lower)return v.x[l.theta]<l.e.min_angle||
                    (v.x[l.theta]==l.e.min_angle&&v.x[l.w]<0);
                if(mode==Mode::upper)return v.x[l.theta]>l.e.stop||
                    (v.x[l.theta]==l.e.stop&&v.x[l.w]>0);
                const double a=acceleration(l,v.x);
                return modes[i]==Mode::lower?a>0:a<0;
            };
            for(std::size_t i=0;i<leaves_.size();++i) {
                Mode candidate=Mode::free;
                if(modes[i]==Mode::free) {
                    if(test(i,Mode::lower,trial))candidate=Mode::lower;
                    else if(test(i,Mode::upper,trial))candidate=Mode::upper;
                    else continue;
                } else if(!test(i,Mode::free,trial))continue;
                double lo=old.time_s,hi=target;
                while(hi-lo>root_tol){
                    const double mid=lo+(hi-lo)/2;
                    if(!(mid>lo&&mid<hi))break;
                    const auto t=rate_step(sys,mid,old,o);
                    if(test(i,candidate,t))hi=mid;else lo=mid;
                }
                if(best==leaves_.size()||hi<earliest){best=i;earliest=hi;bracket_left=lo;next_mode=candidate;}
            }
            if(best==leaves_.size()){accept(std::move(trial));audit();continue;}
            auto v=earliest==target?std::move(trial):rate_step(sys,earliest,old,o);
            accept(v);reset(best,next_mode,bracket_left,earliest,std::move(v));audit();
        }
        return out;
    }

private:
    // Solve BE in rate coordinates. At a very short event-root trial,
    // subtraction (V_new-V_old)/h can amplify rounding and stall Newton.
    // Use the exact rate unknown in the residual, reconstruct the accepted
    // state once, and scale Jacobian columns by h for differential DOFs.
    static ImplicitState rate_step(const ResidualSystem& sys,double t,
            const ImplicitState& previous,const NewtonOptions& o) {
        using namespace implicit_detail;
        validate(sys,o);state_dimensions(sys,previous);
        const double h=t-previous.time_s;
        if(!(std::isfinite(h)&&h>0))throw std::invalid_argument("Invalid hybrid rate step");
        const auto n=sys.differential.size();
        Vector guess=previous.x;
        for(std::size_t i=0;i<n;++i)if(sys.differential[i])guess[i]=0;
        auto unpack=[&](const Vector& z){
            Vector x=z,d(n,0);
            for(std::size_t i=0;i<n;++i)if(sys.differential[i]){
                d[i]=z[i];x[i]=previous.x[i]+h*z[i];
            }
            return std::make_pair(std::move(x),std::move(d));
        };
        auto f=[&](const Vector& z){auto a=unpack(z);return scaled(sys,t,a.first,a.second);};
        Derivative jac=[&](const Vector& z){
            auto a=unpack(z);auto j=sys.jacobian(t,a.first,a.second,1/h);
            for(std::size_t i=0;i<n;++i)for(std::size_t k=0;k<n;++k)
                j[i][k]*=(sys.differential[k]?h:1.)/sys.residual_scale[i];
            return j;
        };
        try{
            auto root=newton(std::move(guess),f,jac,o);auto a=unpack(root.value);
            return {t,std::move(a.first),std::move(a.second),root.error,root.iterations,1};
        }catch(const SolveFailure& e){
            throw SolveFailure(std::string(e.what())+" in hybrid rate step t="+std::to_string(t)+" h="+std::to_string(h));
        }
    }
    struct Link {Branch e;std::size_t q,a,b;};
    struct AreaLink {Branch e;std::size_t q,a,b,z;};
    struct Leaf {Branch e;std::size_t q,a,b,theta,w;};
    Config cfg_;
    ResidualNetwork base_;
    ResidualSystem model_;
    std::vector<std::string> names_;
    std::vector<Link> diodes_,orifices_;
    std::vector<AreaLink> mynard_;
    std::vector<Leaf> leaves_;
    CardiacMechanics mechanics_;
    CoronaryMechanics coronary_;
    static Config base_config(Config cfg){
        // Expanded passive storage and incidence remain in the base network.
        // The optional coronary module validates and replaces their laws.
        cfg.coronary.clear();
        // Substitute only the rows that CardiacMechanics explicitly owns.
        // The original Config is retained, validated and used by that module.
        for(auto& n:cfg.nodes)n=mechanical_base_node(n);
        cfg.diaphragms.clear();cfg.hearts.clear();
        for(auto& e:cfg.branches){
            if(e.bed){
                if(e.valve||e.dynamic_valve||e.cq!=0||e.r!=0||e.l!=0||e.k!=0||e.qinit!=0)
                    throw std::invalid_argument("Conflicting pressure-dependent bed laws");
                e.r=1;e.bed.reset();continue;
            }
            if(e.dynamic_valve||e.cq>0) {
                if(e.valve||e.r!=0||e.l!=0||e.k!=0||(e.dynamic_valve&&e.cq>0))
                    throw std::invalid_argument("Conflicting branch laws");
                const bool area=bool(e.dynamic_valve);
                e.r=1;e.l=area?1:0;e.dynamic_valve.reset();e.cq=e.kp=e.kf=e.kb=e.kv=e.stop=e.reference=e.min_angle=0;
                if(!area)e.qinit=0;
            } else if(e.valve&&e.l>0)e.valve=false;
        }
        return cfg;
    }
    std::size_t append(const std::string& name,double scale,bool differential=true){
        if(std::find(names_.begin(),names_.end(),name)!=names_.end())throw std::invalid_argument("Duplicate hybrid state");
        names_.push_back(name);model_.differential.push_back(differential);model_.residual_scale.push_back(scale);
        return names_.size()-1;
    }
    static double leaf_area(const Leaf& l,double theta){
        const double x=std::clamp(theta,l.e.min_angle,l.e.stop);
        const double ratio=(1-std::cos(x))/(1-std::cos(l.e.reference));
        return l.e.cq*ratio*ratio;
    }
    static double acceleration(const Leaf& l,const Vector& x){
        const double th=std::clamp(x[l.theta],l.e.min_angle,l.e.stop);
        return (l.e.kp*(x[l.a]-x[l.b])+l.e.kb*x[l.q])*std::cos(th)
            -l.e.kf*x[l.w]-l.e.kv*std::max(0.,x[l.q])*std::sin(2*th);
    }
    ResidualSystem system(std::vector<Mode> modes,bool initial,const ImplicitState* old=nullptr,
                          bool remap_zero_area=false)const {
        auto s=model_;
        const auto n=base_.names().size();
        // Zero-Amin states are locally eliminated at each time-discrete
        // solve. Their previous values remain immutable physical history.
        // Positive-Amin, other branch laws and initial solve are unchanged.
        if(!initial&&old)for(const auto& m:mynard_)if(m.e.dynamic_valve->amin==0){
            s.differential[m.q]=false;s.differential[m.z]=false;
            s.residual_scale[m.q]=1.;s.residual_scale[m.z]=.001;
        }
        s.residual=[this,modes,initial,n,old,remap_zero_area](double t,const Vector& x,const Vector& d){
            Vector bx(x.begin(),x.begin()+static_cast<std::ptrdiff_t>(n));
            Vector bd(d.begin(),d.begin()+static_cast<std::ptrdiff_t>(n));
            auto f=model_.residual(t,bx,bd);f.resize(names_.size(),0);
            for(const auto& z:diodes_) {
                const double q=x[z.q],dp=x[z.a]-x[z.b];
                const double mom=z.e.l*d[z.q]+(z.e.r+z.e.k*std::abs(q))*q-dp;
                if(initial) f[z.q]=q==0?z.e.l*d[z.q]-std::max(0.,dp):mom;
                else f[z.q]=std::min(q,mom/std::max(z.e.r,1e-3));
            }
            for(const auto& z:orifices_)
                f[z.q]=x[z.q]-z.e.cq*std::sqrt(std::max(0.,x[z.a]-x[z.b]));
            for(const auto& m:mynard_) {
                const auto& v=*m.e.dynamic_valve;
                const double pressure=1333.22*(x[m.a]-x[m.b]),z=x[m.z],q=x[m.q];
                const double area=v.amin+(v.amax-v.amin)*z;
                if(remap_zero_area&&v.amin==0){
                    // This is a zero-duration consistency solve, not a
                    // physical valve step. The mixed initializer freezes
                    // q and z as differential history. Use the same
                    // rounding envelope as area_endpoint; never modify x.
                    if(!initial||old||z< -1e-12||z>1.+1e-12)
                        throw SolveFailure("Invalid zero-area remap history");
                    const double opening=std::clamp(z,0.,1.);
                    const double a=v.amax*opening;
                    const double rate=(pressure>=0?v.kvo:v.kvc)*pressure;
                    f[m.z]=d[m.z]-rate*(pressure>=0?1.-opening:opening);
                    if(a==0.){
                        if(std::abs(q)>1e-10)throw SolveFailure("Sealed valve has nonzero history flow");
                        f[m.q]=d[m.q];
                    }else{
                        // Avoid q*q underflow and a fabricated area floor.
                        const double drag=.5*q*(std::abs(q)/a);
                        f[m.q]=v.length*d[m.q]-a*pressure/v.rho+drag;
                    }
                }else if(!initial&&old&&v.amin==0){
                    const auto e=area_endpoint(v,old->x[m.z],old->x[m.q],x[m.a]-x[m.b],t-old->time_s);
                    f[m.z]=z-e.opening;f[m.q]=q-e.flow;
                }else{
                    const double rate=(pressure>=0?v.kvo:v.kvc)*pressure;
                    f[m.z]=d[m.z]-rate*(pressure>=0?1-z:z);
                    if(initial&&area==0&&q==0)f[m.q]=d[m.q];
                    else {
                        if(!(area>0))throw SolveFailure("Nonpositive trial valve area");
                        f[m.q]=v.length*d[m.q]-area*pressure/v.rho+.5*q*std::abs(q)/area;
                    }
                }
            }
            for(std::size_t i=0;i<leaves_.size();++i) {
                const auto& l=leaves_[i];const double dp=x[l.a]-x[l.b],th=x[l.theta];
                const double area=leaf_area(l,th),q=x[l.q];
                // Solve the equivalent pressure graph when the orifice is
                // appreciably open: the forward sqrt graph is singular at
                // zero pressure drop. Keep the zero-area graph exact.
                if(area>=1.) f[l.q]=q*std::abs(q)/area-area*dp;
                else f[l.q]=q-area*std::copysign(std::sqrt(std::abs(dp)),dp);
                if(modes[i]==Mode::free) {
                    f[l.theta]=d[l.theta]-x[l.w];f[l.w]=d[l.w]-acceleration(l,x);
                } else {
                    f[l.theta]=d[l.theta];f[l.w]=d[l.w];
                }
            }
            mechanics_.residual(t,x,d,f);
            if(!cfg_.coronary.empty())coronary_.residual(x,f);
            return f;
        };
        // Analytic base assembly plus row-local finite differences for the
        // added nonlinear laws. No differencing of the entire dense system.
        // At complementarity kinks, use the branch of min selected by the
        // current state (active constraint q=0 versus open momentum).
        s.jacobian=[this,modes,n,initial,old](double t,const Vector& x,const Vector& d,double alpha) {
            Vector bx(x.begin(),x.begin()+static_cast<std::ptrdiff_t>(n));
            Vector bd(d.begin(),d.begin()+static_cast<std::ptrdiff_t>(n));
            auto j=model_.jacobian(t,bx,bd,alpha);j.resize(names_.size());
            for(auto& row:j)row.resize(names_.size(),0);
            auto clear=[&](std::size_t row){std::fill(j[row].begin(),j[row].end(),0);};
            for(const auto& z:diodes_){
                const double q=x[z.q],dp=x[z.a]-x[z.b],scale=std::max(z.e.r,1e-3);
                const double mom=z.e.l*d[z.q]+(z.e.r+z.e.k*std::abs(q))*q-dp;
                clear(z.q);
                if(q<=mom/scale)j[z.q][z.q]=1;
                else {j[z.q][z.q]=(z.e.l*alpha+z.e.r+2*z.e.k*std::abs(q))/scale;
                    j[z.q][z.a]=-1/scale;j[z.q][z.b]=1/scale;}
            }
            for(const auto& z:orifices_) {
                const double dp=x[z.a]-x[z.b];clear(z.q);j[z.q][z.q]=1;
                if(dp>0){const double g=z.e.cq/(2*std::sqrt(std::max(dp,1e-12)));j[z.q][z.a]=-g;j[z.q][z.b]=g;}
            }
            for(const auto& m:mynard_){
                const auto& v=*m.e.dynamic_valve;const double p=1333.22*(x[m.a]-x[m.b]);
                const double z=x[m.z],q=x[m.q],delta=v.amax-v.amin,area=v.amin+delta*z;
                const double k=p>=0?v.kvo:v.kvc,rate=k*p;
                clear(m.z);clear(m.q);
                if(!initial&&old&&v.amin==0){
                    const auto e=area_endpoint(v,old->x[m.z],old->x[m.q],x[m.a]-x[m.b],t-old->time_s);
                    j[m.z][m.z]=1;j[m.q][m.q]=1;
                    j[m.z][m.a]=-e.opening_dp;j[m.z][m.b]=e.opening_dp;
                    j[m.q][m.a]=-e.flow_dp;j[m.q][m.b]=e.flow_dp;
                    continue;
                }
                j[m.z][m.z]=alpha+(p>=0?rate:-rate);
                const double g=-1333.22*k*(p>=0?1-z:z);j[m.z][m.a]=g;j[m.z][m.b]=-g;
                j[m.q][m.q]=v.length*alpha+std::abs(q)/area;
                j[m.q][m.z]=-delta*(p/v.rho+.5*q*std::abs(q)/(area*area));
                j[m.q][m.a]=-1333.22*area/v.rho;j[m.q][m.b]=-j[m.q][m.a];
            }
            for(std::size_t i=0;i<leaves_.size();++i){
                const auto& l=leaves_[i];const double dp=x[l.a]-x[l.b],q=x[l.q];
                const double th=std::clamp(x[l.theta],l.e.min_angle,l.e.stop);
                const double sign=(x[l.theta]>=l.e.min_angle&&x[l.theta]<=l.e.stop)?1.:0.;
                const double denom=1-std::cos(l.e.reference),ratio=(1-std::cos(th))/denom;
                clear(l.q);clear(l.theta);clear(l.w);
                const double area=l.e.cq*ratio*ratio;
                const double da=2*l.e.cq*ratio*std::sin(th)/denom*sign;
                if(area>=1.){
                    j[l.q][l.q]=2*std::abs(q)/area;
                    j[l.q][l.a]=-area;j[l.q][l.b]=area;
                    j[l.q][l.theta]=-(q*std::abs(q)/(area*area)+dp)*da;
                }else{
                    j[l.q][l.q]=1;
                    const double g=area/(2*std::sqrt(std::max(std::abs(dp),1e-12)));
                    j[l.q][l.a]=-g;j[l.q][l.b]=g;
                    j[l.q][l.theta]=-da*std::copysign(std::sqrt(std::abs(dp)),dp);
                }
                if(modes[i]==Mode::free){
                    j[l.theta][l.theta]=alpha;j[l.theta][l.w]=-1;
                    j[l.w][l.w]=alpha+l.e.kf;
                    j[l.w][l.a]=-l.e.kp*std::cos(th);j[l.w][l.b]=-j[l.w][l.a];
                    j[l.w][l.q]=-l.e.kb*std::cos(th)+(q>0?l.e.kv*std::sin(2*th):0.);
                    j[l.w][l.theta]=((l.e.kp*dp+l.e.kb*q)*std::sin(th)+
                        2*l.e.kv*std::max(0.,q)*std::cos(2*th))*sign;
                }else {j[l.theta][l.theta]=alpha;j[l.w][l.w]=alpha;}
            }
            mechanics_.jacobian(t,x,j,alpha);
            if(!cfg_.coronary.empty())coronary_.jacobian(x,j);
            return j;
        };
        // The remap graph is used only by consistent_initial, whose mixed
        // Jacobian is differenced. Do not expose the ordinary step Jacobian
        // for its special sealed-area rate rows.
        if(remap_zero_area)s.jacobian={};
        return s;
    }
};
} // namespace eon::cardio::experimental
