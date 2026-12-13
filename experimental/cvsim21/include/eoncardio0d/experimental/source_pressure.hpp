#pragma once
#include <eoncardio0d/experimental/cvsim21.hpp>

namespace eon::cardio::experimental::cvsim21 {

// Independent pressure-coordinate comparator. The exact incidence graph
// and prior source-compatible clock/reflex are reused, but the pressure
// ODE is integrated directly. It deliberately does NOT repair inventory.
// It is a source-discretization diagnostic, not the conservative solver.
class SourcePressureModel {
    Parameters p_;
    TiltSchedule tilt_;
    HeldtReflex controller_;
    Clock clock_;
    Effects e_;
    V21 pressure_{};
    double t_=0,initial_=0,max_drift_=0,max_latch_jump_=0;
    std::size_t latch_changes_=0;
    bool reflex_;
    struct Cap {std::array<double,4> c{},d{};};
    Cap heart(const Clock& x)const{
        Cap r;
        const auto one=[&](std::size_t j,double age,double ts,double cd,double cs,bool vent){
            const double delta=1/cs-1/cd;double E=1/cd,Edot=0;
            if(!(vent&&age<=0)){
                if(age<=ts){
                    E=.5*delta*(1-std::cos(pi*age/ts))+1/cd;
                    Edot=.5*pi*delta*std::sin(pi*age/ts)/ts;
                }else if(age<=1.5*ts){
                    E=.5*delta*(1+std::cos(2.*pi*(age-ts)/ts))+1/cd;
                    Edot=-1.*pi*delta*std::sin(2.*pi*(age-ts)/ts)/ts;
                }
            }
            r.c[j]=1/E;r.d[j]=-1./(E*E)*Edot;
        };
        one(0,x.a,x.ta,p_[43],p_[44],false);
        one(1,x.v,x.tv,p_[45],x.latched[0],true);
        one(2,x.a,x.ta,p_[49],p_[50],false);
        one(3,x.v,x.tv,p_[51],x.latched[1],true);
        return r;
    }
    // Literal released up/hold tilt values, for numerical comparison.
    // Never invoke the discontinuous return branch in this comparator.
    struct Bias {Stress stress;double dpth=0;};
    Bias forcing(double t)const{
        Bias b;b.stress.thoracic=p_[31];
        if(!tilt_.enabled||t<tilt_.start)return b;
        if(t>tilt_.start+tilt_.ramp+tilt_.hold)throw std::runtime_error("Comparator excludes source return");
        const double a=tilt_.angle_deg*pi/180.,tau=276.,
            q=(p_[74]/tilt_.ramp)*std::sin(a)/std::sin(85.*pi/180.),con1=(-3.5/.738)*std::sin(a);
        double angle=a,gd=0;
        if(t<=tilt_.start+tilt_.ramp){
            const double u=t-tilt_.start;
            angle=a*(1.-std::cos(pi*u/tilt_.ramp))/2.;
            gd=.738*std::cos(angle)*a/2.*std::sin(pi*u/tilt_.ramp)*pi/tilt_.ramp;
            b.stress.leak=q*(1.-std::exp(-u/tau));
            b.stress.loss=q*(u-tau*(1.-std::exp(-u/tau)));
        }else{
            const double u=t-tilt_.start-tilt_.ramp;
            b.stress.leak=q*(1.-std::exp(-tilt_.ramp/tau))*std::exp(-u/tau);
            b.stress.loss=q*tilt_.ramp*(1.-tau*(1.-std::exp(-tilt_.ramp/tau))*std::exp(-u/tau)/tilt_.ramp);
        }
        const double g=.738*std::sin(angle);
        b.stress.angle_deg=angle*180./pi;b.stress.thoracic=p_[31]+con1*g;b.dpth=con1*gd;b.stress.carotid=p_[14]*g;
        for(std::size_t i=0;i<15;++i)b.stress.grav[i]=p_[121+i]/((i==6||i==11||i==12||i==13)?3.:2.)*g;
        return b;
    }
    static int chamber(std::size_t i){return i==15?0:i==16?1:i==19?2:i==20?3:-1;}
    double zero(std::size_t i,const Effects& e)const{
        if(i==3)return e.v0[0];
        if(i==8)return e.v0[1];
        if(i==10)return e.v0[2];
        if(i==12)return e.v0[3];
        return p_[Model::zi[i]];
    }
    struct Eval {V21 d{},volume{};Q24 flow{};Stress stress;};
    Eval evaluate(const V21& x,const Clock& clock,const Effects& eff,double t)const{
        Eval f;const auto bias=forcing(t);f.stress=bias.stress;
        const auto cc=heart(clock);V21 net{};
        for(std::size_t j=0;j<Model::edges.size();++j){
            const auto& b=Model::edges[j];
            const double g=b.gravity>=0?f.stress.grav[static_cast<std::size_t>(b.gravity)]:0.;
            const double r=b.control>=0?eff.resistance[static_cast<std::size_t>(b.control)]:p_[b.r];
            double drive=x[b.a]-x[b.b]+b.sgn*g;
            if(b.kind==2){
                // Match the published waterfall branches; the equality
                // limit is chosen continuously rather than retaining stale Q.
                if(x[b.a]+g>x[b.b]&&x[b.b]>f.stress.thoracic)drive=x[b.a]-x[b.b]+g;
                else if(x[b.a]+g>f.stress.thoracic&&f.stress.thoracic>x[b.b])drive=x[b.a]-f.stress.thoracic+g;
                else drive=std::max(0.,x[b.a]+g-std::max(x[b.b],f.stress.thoracic));
            }
            if(b.kind!=0)drive=std::max(0.,drive);
            f.flow[j]=drive/r;net[b.a]-=f.flow[j];net[b.b]+=f.flow[j];
        }
        net[10]-=7./63.*f.stress.leak;net[12]-=40./63.*f.stress.leak;net[13]-=16./63.*f.stress.leak;
        for(std::size_t i=0;i<21;++i){
            const int k=chamber(i),nl=Model::nonlinear(i);
            const double ext=Model::thorax[i]?f.stress.thoracic:0.;
            const double extdot=Model::thorax[i]?bias.dpth:0.;
            const double C=k>=0?cc.c[static_cast<std::size_t>(k)]:p_[Model::ci[i]];
            const double Cdot=k>=0?cc.d[static_cast<std::size_t>(k)]:0.;
            double cap=C,vol=C*(x[i]-ext);
            if(nl>=0){
                const double vmax=p_[static_cast<std::size_t>(nl)],con=pi*C/2./vmax,dp=x[i]-ext;
                cap=C/(1.+con*con*dp*dp);vol=2.*vmax*std::atan(con*dp)/pi;
            }
            f.volume[i]=zero(i,eff)+vol;
            f.d[i]=((ext-x[i])*Cdot+net[i])/cap+extdot;
        }
        if(!finite(f.volume)||!finite(f.flow)||!finite(f.d))throw std::runtime_error("Invalid pressure comparison");
        return f;
    }
    static V21 add(const V21& a,const V21& d,double h){
        V21 x=a;for(std::size_t i=0;i<21;++i)x[i]+=h*d[i];return x;
    }
public:
    SourcePressureModel(Parameters p,V21 x,TiltSchedule tilt,bool reflex)
        :p_(p),tilt_(tilt),controller_(p),clock_(Clock::initial(p)),e_(Effects::initial(p)),pressure_(x),reflex_(reflex){
        const auto f=evaluate(pressure_,clock_,e_,t_);initial_=std::accumulate(f.volume.begin(),f.volume.end(),0.);
    }
    Fields fields()const{
        const auto f=evaluate(pressure_,clock_,e_,t_);
        return {pressure_,f.d,f.flow,f.stress};
    }
    V21 volume()const{return evaluate(pressure_,clock_,e_,t_).volume;}
    const Clock& clock()const{return clock_;}
    const Effects& effects()const{return e_;}
    double time()const{return t_;}
    double loss()const{return forcing(t_).stress.loss;}
    double initial_volume()const{return initial_;}
    double drift()const{return max_drift_;}
    double latch_jump()const{return max_latch_jump_;}
    std::size_t latch_changes()const{return latch_changes_;}
    void advance(double dt){
        const auto k1=evaluate(pressure_,clock_,e_,t_);
        const auto mid=clock_.advance(p_,dt/2,e_.hr,e_.compliance);
        const auto end=clock_.endpoint(mid,p_,dt,e_.hr,e_.compliance);
        const auto k2=evaluate(add(pressure_,k1.d,dt/2),mid,e_,t_+dt/2);
        const auto k3=evaluate(add(pressure_,k2.d,dt/2),mid,e_,t_+dt/2);
        const auto k4=evaluate(add(pressure_,k3.d,dt),end,e_,t_+dt);
        V21 x=pressure_;
        for(std::size_t i=0;i<21;++i)x[i]+=dt/6.*(k1.d[i]+k4.d[i]+2.*(k2.d[i]+k3.d[i]));
        const auto before=evaluate(x,end,e_,t_+dt);
        HeldtReflex::Input in{t_+dt,dt,x[0],x[15],before.stress.thoracic,before.stress.carotid,
            {x[3],x[8],x[10],x[12]},{0,0},reflex_,reflex_};
        const auto eff=controller_.advance(in);
        const Effects updated{eff.hr,eff.compliance,eff.resistance,eff.unstressed};
        const std::array<std::size_t,4> vein{3,8,10,12};
        for(std::size_t i=0;i<4;++i)x[vein[i]]=eff.pressure[i];
        // Compare the volume represented by the same endpoint pressure
        // under old vs newly latched systolic compliance, holding the
        // endpoint clock age fixed. This diagnoses discontinuous parameter
        // updates, not the full cause of feedback/phase discrepancy.
        if(end.latched!=clock_.latched){
            auto old=end;old.latched=clock_.latched;
            const auto oldf=evaluate(x,old,updated,t_+dt),newf=evaluate(x,end,updated,t_+dt);
            for(std::size_t j:{std::size_t{16},std::size_t{20}})
                max_latch_jump_=std::max(max_latch_jump_,std::abs(newf.volume[j]-oldf.volume[j]));
            ++latch_changes_;
        }
        clock_=end;e_=updated;pressure_=x;t_+=dt;
        const auto f=evaluate(pressure_,clock_,e_,t_);
        max_drift_=std::max(max_drift_,std::abs(std::accumulate(f.volume.begin(),f.volume.end(),0.)+f.stress.loss-initial_));
    }
};
} // namespace eon::cardio::experimental::cvsim21
