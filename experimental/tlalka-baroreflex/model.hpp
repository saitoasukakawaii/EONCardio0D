#pragma once

// Equation-based 11-reservoir model for the Tlalka et al. study (2026).
// State entries 0..10 are changes of total reservoir content relative to
// the unknown baseline unstressed volumes. Venous tone changes wall load,
// never the inventory. Units are mL, mmHg, s.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <stdexcept>

namespace eon::cardio::experimental::tlalka {
constexpr double pi=3.14159265358979323846;
constexpr double alpha=2000/pi;

enum Space : std::size_t { LV,Ao,UpperA,UpperV,LowerA,LowerV,RA,RV,PulmA,PulmV,LA,
                           Filter,SymPeriod,UpperR,LowerR,LeftPeak,RightPeak,VagPeriod,
                           UpperTone,LowerTone,Count };
using State=std::array<double,Count>;
using Chambers=std::array<double,11>;
using Flow=std::array<double,12>;

struct Link {std::size_t from,to; double r; bool valve;};
constexpr std::array<Link,12> paths{{
    {LV,Ao,.005,true},{Ao,UpperA,.01,false},{UpperA,UpperV,2.,false},
    {UpperV,RA,.038,false},{UpperA,LowerA,.001,false},{LowerA,LowerV,1.5,false},
    {LowerV,RA,.016,true},{RA,RV,.005,true},{RV,PulmA,.005,true},
    {PulmA,PulmV,.04,false},{PulmV,LA,.0056,false},{LA,LV,.005,true}
}};

enum class Law { supplement, eq10, slope6, eq6 };
struct Gains { double setpoint,tau,exponent,arterial,period,venous; };
// Table 4, baseline and two reported solutions, without re-optimizing.
constexpr std::array<Gains,3> sets{{
    {92,2,.0675,.53,-.13,-265.4},
    {94,44,.15,2.99,-.35,-97},
    {95,43,.15,2.96,-.34,-96}
}};

struct Beat {
    double start=0,period=.83,left_peak=1.75,right_peak=.52;
    int index=0;
    double end() const { return start+period; }
    double phase(double t) const { return std::clamp((t-start)/period,0.,1.); }
};

struct Reading {
    Chambers pressure{};
    Flow flow{};
    double afferent=0,venous_rate=0;
};
struct Signals {double cardiac,venous,vagal;};

// Applied intraluminal contribution obtained by integrating the source
// derivative. The auxiliary sign-changing waveform is not an ODE input.
inline double bias(double t) {
    if(t<=280 || t>=550) return 0;
    if(t<310) return -30*(1-std::cos(pi*(t-280)/30));
    if(t<=520) return -60;
    return -30*(1+std::cos(pi*(t-520)/30));
}

inline double activation(double phase,double start,double top,double end) {
    if(phase<=start || phase>=end) return 0;
    if(phase<top) return .5*(1-std::cos(pi*(phase-start)/(top-start)));
    return .5*(1+std::cos(pi*(phase-top)/(end-top)));
}

inline double limit(Law law) {
    return (law==Law::eq6 || law==Law::slope6)?1000.:500.;
}

// Primitive and slope of the differential venous pressure law. The two
// printed derivations and the supplementary equations are kept separate.
struct Wall {double p,dp;};
inline Wall wall(Law law,double stressed,double compliance) {
    if(!(std::abs(stressed)<limit(law)) || !(compliance>0))
        throw std::domain_error("outside the first venous pressure branch");
    const double z=std::tan(stressed/alpha),s=1+z*z;
    if((law==Law::supplement || law==Law::eq10) && !(std::abs(z)<1.))
        throw std::domain_error("venous pressure singularity at machine precision");
    switch(law) {
    case Law::supplement:
        return {alpha/compliance*(2*std::atanh(z)-z),s*s/((1-z*z)*compliance)};
    case Law::eq10:
        return {alpha/compliance*std::atanh(z),s/((1-z*z)*compliance)};
    case Law::eq6:
    case Law::slope6:
        return {alpha/compliance*z,s/compliance};
    }
    throw std::domain_error("unknown venous law");
}

inline double logistic(double x) {
    const double e=std::exp(-std::abs(x));
    return (x>=0?1:e)/(1+e);
}

class Model {
public:
    const Law law;
    const Gains gains;
    const bool feedback,rounded;
    const double pole,zero_ratio;
    State start{};
    Chambers compliance{};
    Flow resistance{};
    double upper_offset=0,lower_offset=0;

    double constant(double x) const {
        return rounded ? static_cast<double>(static_cast<float>(x)) : x;
    }

    Model(Law mode,std::size_t setting,bool closed=true,bool single=false):
        Model(mode,sets.at(setting),closed,single) {}

    Model(Law mode,Gains params,bool closed=true,bool single=false):
        law(mode),gains(params),feedback(closed),rounded(single),
        pole(constant(2.076)),zero_ratio(constant(6.37)/pole) {
        for(double value:{gains.setpoint,gains.tau,gains.exponent,gains.arterial,
                          gains.period,gains.venous})
            if(!std::isfinite(value)) throw std::invalid_argument("nonfinite control parameter");
        if(!(gains.tau>0 && gains.exponent>=0 && gains.arterial>=0))
            throw std::invalid_argument("invalid control parameter");
        const Chambers linear{10,.28,2.05,61.11,1.67,50,1/.12,1/.06,5.8,25.37,1/.27};
        for(std::size_t i=0;i<linear.size();++i) {
            compliance[i]=constant(linear[i]);
            start[i]=7*linear[i];
        }
        for(std::size_t i=0;i<paths.size();++i) resistance[i]=constant(paths[i].r);
        if(law==Law::eq6) {
            for(auto i:{UpperV,LowerV})
                start[i]=alpha*std::atan(7*compliance[i]/alpha);
        }
        upper_offset=7-wall(law,start[UpperV],compliance[UpperV]).p;
        lower_offset=7-wall(law,start[LowerV],compliance[LowerV]).p;
        // Filter = afferent pressure - (zero/pole) * aortic pressure.
        start[Filter]=100-zero_ratio*7;
    }

    Beat next(const Beat& previous,const State& y) const {
        Beat result{previous.end(),constant(.83)+y[SymPeriod]+y[VagPeriod],
                    constant(1.75)+y[LeftPeak],constant(.52)+y[RightPeak],previous.index+1};
        if(!(result.period>.05 && result.period<10 && result.left_peak>0 && result.right_peak>0))
            throw std::domain_error("invalid beat event");
        return result;
    }

    Reading observe(const State& x,double time,const Beat& beat) const {
        Reading result;
        auto& p=result.pressure;
        const double phase=beat.phase(time);
        const double ev=activation(phase,0,constant(.30),constant(.45));
        const double ea=activation(phase,constant(.90),constant(.96),1.);
        const auto heart=[&](Space i,double minimum,double peak,double driver) {
            const double e=constant(minimum);
            return (e+(peak-e)*driver)*(7/e+(x[i]-start[i]));
        };
        p[LV]=heart(LV,.10,beat.left_peak,ev);
        p[RV]=heart(RV,.06,beat.right_peak,ev);
        p[LA]=heart(LA,.27,constant(.50),ea);
        p[RA]=heart(RA,.12,constant(.24),ea);
        for(auto i:{Ao,UpperA,LowerA,PulmA,PulmV}) p[i]=7+(x[i]-start[i])/compliance[i];
        const auto up=wall(law,x[UpperV]-x[UpperTone],compliance[UpperV]);
        const auto low=wall(law,x[LowerV]-x[LowerTone],compliance[LowerV]);
        p[UpperV]=upper_offset+up.p;
        p[LowerV]=lower_offset+low.p+bias(time);
        for(std::size_t j=0;j<paths.size();++j) {
            const Link path=paths[j];
            double r=resistance[j];
            if(j==2) r+=x[UpperR];
            if(j==5) r+=x[LowerR];
            const double dp=p[path.from]-p[path.to];
            if(path.valve && dp<0) r*=1000;
            if(!(r>0 && std::isfinite(r) && std::isfinite(dp)))
                throw std::domain_error("invalid mechanical state");
            result.flow[j]=dp/r;
        }
        // Local decay rates with neighbouring pressures held fixed.
        // Bound the lower venous valve conductance by the forward value.
        result.venous_rate=std::max(up.dp*(1/(resistance[2]+x[UpperR])+1/resistance[3]),
                                    low.dp*(1/(resistance[5]+x[LowerR])+1/resistance[6]));
        result.afferent=x[Filter]+zero_ratio*p[Ao];
        return result;
    }

    State derivative(const State& x,const Reading& reading,Signals past) const {
        State d{};
        for(std::size_t j=0;j<paths.size();++j) {
            d[paths[j].from]-=reading.flow[j];
            d[paths[j].to]+=reading.flow[j];
        }
        const double p=reading.pressure[Ao];
        d[Filter]=((1-zero_ratio)*p-x[Filter])/pole;
        if(!feedback) return d;
        const auto aff=[&](double delayed) {
            return constant(2.52)+(constant(47.78)-constant(2.52))*
                logistic((delayed-gains.setpoint)/constant(11.758));
        };
        const auto sym=[&](double delayed) {
            const double low=constant(2.10);
            const double f=low+(constant(16.11)-low)*std::exp(-gains.exponent*aff(delayed));
            return std::log1p(std::max(0.,f-constant(2.66)));
        };
        const double fast=sym(past.cardiac),slow=sym(past.venous);
        const double vag=constant(3.2)+(6.3-constant(3.2))*logistic((aff(past.vagal)-25)/constant(7.06));
        d[SymPeriod]=(gains.period*fast-x[SymPeriod])/gains.tau;
        d[VagPeriod]=(.09*vag-x[VagPeriod])/(.75*gains.tau);
        d[UpperR]=(1.31*gains.arterial*fast-x[UpperR])/6;
        d[LowerR]=(gains.arterial*fast-x[LowerR])/6;
        d[LeftPeak]=(constant(.475)*fast-x[LeftPeak])/8;
        d[RightPeak]=(constant(.282)*fast-x[RightPeak])/8;
        d[UpperTone]=(gains.venous*slow-x[UpperTone])/20;
        d[LowerTone]=(.5*gains.venous*slow-x[LowerTone])/20;
        return d;
    }
};

inline double inventory(const State& x) {
    double v=0;
    for(std::size_t i=0;i<=LA;++i) v+=x[i];
    return v;
}
}
