#pragma once
#include "model.hpp"
#include <limits>
#include <vector>

namespace eon::cardio::experimental::tlalka {

// Retain only the five seconds needed by the longest delay. Slopes are
// determined by accepted states, never by uncommitted Runge-Kutta stages.
class History {
    struct Sample { double value,slope; };
    std::vector<Sample> ring;
    int hz,last=-1;
public:
    explicit History(int rate):hz(rate) {
        if(rate<1000 || rate>16000) throw std::invalid_argument("invalid history frequency");
        ring.resize(static_cast<std::size_t>(5*rate+2));
    }

    void record(const Model& model,const Reading& r) {
        const double da=(r.flow[0]-r.flow[1])/model.compliance[Ao];
        const double dz=(r.pressure[Ao]-r.afferent)/model.pole+model.zero_ratio*da;
        if(!std::isfinite(r.afferent) || !std::isfinite(dz))
            throw std::domain_error("invalid feedback history");
        ring[static_cast<std::size_t>(++last)%ring.size()]={r.afferent,dz};
    }

    double read(double time) const {
        if(time<0) return 100.;
        const double pos=time*hz;
        if(!(pos<last && pos>=last-static_cast<int>(ring.size())+1))
            throw std::domain_error("requested unavailable feedback history");
        const auto i=static_cast<std::size_t>(pos);
        const double f=pos-static_cast<double>(i);
        const Sample a=ring[i%ring.size()],b=ring[(i+1)%ring.size()];
        return a.value+(b.value-a.value)*f*f*(3-2*f)
                +f*(1-f)*((1-f)*a.slope-f*b.slope)/hz;
    }

    Signals past(double time) const {
        return {read(time-2.),read(time-5.),read(time-.2)};
    }
};

struct Balance {
    double drift=0,upper=0,lower=0;
    std::size_t splits=0,valve_splits=0;
    int max_depth=0;
    void check(const Model& model,const State& x) {
        if(!std::isfinite(inventory(x))) throw std::domain_error("invalid inventory");
        drift=std::max(drift,std::abs(inventory(x)-inventory(model.start)));
        upper=std::max(upper,std::abs(x[UpperV]-x[UpperTone]));
        lower=std::max(lower,std::abs(x[LowerV]-x[LowerTone]));
    }
};

inline State displace(const State& x,const State& rate,double h) {
    State y{};
    for(std::size_t j=0;j<Count;++j) y[j]=x[j]+h*rate[j];
    return y;
}

struct Transport {
    double av=0,av_back=0,mv=0,mv_back=0,pressure_time=0;
    void add(const Reading& r,double weight) {
        av+=weight*r.flow[0];
        mv+=weight*r.flow[11];
        av_back+=weight*std::max(0.,-r.flow[0]);
        mv_back+=weight*std::max(0.,-r.flow[11]);
        pressure_time+=weight*r.pressure[Ao];
    }
    Transport& operator+=(const Transport& y) {
        av+=y.av; av_back+=y.av_back;
        mv+=y.mv; mv_back+=y.mv_back;
        pressure_time+=y.pressure_time;
        return *this;
    }
};

inline bool admissible(const Model& model,const State& x) {
    return std::abs(x[UpperV]-x[UpperTone])<limit(model.law) &&
           std::abs(x[LowerV]-x[LowerTone])<limit(model.law);
}

// Reject a trial locally if it approaches a singular wall too quickly.
// A rejected step contributes neither transport nor history.
inline Transport step(const Model& model,const History& history,const Beat& beat,
                      State& x,double t,double end,Balance& balance,double cap,
                      bool crossings=false,int depth=0) {
    const double h=end-t,mid=t+h/2;
    Transport moved;
    int signs=-1;
    bool reversal=false;
    auto rates=[&](const State& y,double at,double weight,State& out) {
        if(!admissible(model,y)) return false;
        const Reading r=model.observe(y,at,beat);
        if(h*r.venous_rate>cap) return false;
        if(crossings && h>1./64000+2e-13) {
            int mask=0;
            for(std::size_t k:{0u,6u,7u,8u,11u})
                if(r.flow[k]>0) mask|=1<<k;
            if(signs>=0 && signs!=mask) {
                reversal=true;
                return false;
            }
            signs=mask;
        }
        out=model.derivative(y,r,model.feedback?history.past(at):Signals{});
        moved.add(r,weight);
        return true;
    };
    State a,b,c,d;
    if(rates(x,t,h/6,a) && rates(displace(x,a,h/2),mid,h/3,b) &&
       rates(displace(x,b,h/2),mid,h/3,c) && rates(displace(x,c,h),end,h/6,d)) {
        State next{};
        for(std::size_t j=0;j<Count;++j)
            next[j]=x[j]+h*(a[j]+2*(b[j]+c[j])+d[j])/6;
        if(admissible(model,next)) {
            x=next;
            balance.max_depth=std::max(balance.max_depth,depth);
            if(depth) balance.check(model,x);
            return moved;
        }
    }
    if(depth>=20 || !(mid>t && mid<end))
        throw std::domain_error("local subdivision exhausted");
    ++balance.splits;
    if(reversal) ++balance.valve_splits;
    State trial=x;
    auto left=step(model,history,beat,trial,t,mid,balance,cap,crossings,depth+1);
    left+=step(model,history,beat,trial,mid,end,balance,cap,crossings,depth+1);
    x=trial;
    return left;
}

struct Snapshot {
    double t;
    State x;
    Reading read;
    Beat beat;  // right-continuous clock
    Transport moved;  // since the preceding sample, including off-grid events
    bool on_grid;
};

template<class Observer>
Balance run(const Model& model,int hz,double seconds,Observer&& observe,
            double cap=1.6,bool crossings=false) {
    History history(hz);
    if(!(cap>0 && cap<=2.)) throw std::invalid_argument("invalid venous rate cap");
    if(!(seconds>0 && seconds<=1000) || std::abs(std::round(hz*seconds)-hz*seconds)>1e-7)
        throw std::invalid_argument("expected a positive whole number of steps");
    const int total=static_cast<int>(std::round(seconds*hz));
    Beat beat;
    State x=model.start;
    Balance balance;
    auto publish=[&](double t,Transport transport,bool grid) {
        auto r=model.observe(x,t,beat);
        balance.check(model,x);
        if(grid) history.record(model,r);
        observe(Snapshot{t,x,r,beat,transport,grid});
    };
    publish(0,{},true);
    for(int n=1;n<=total;++n) {
        double t=(n-1)/static_cast<double>(hz);
        const double end=n/static_cast<double>(hz);
        const double tol=32*std::numeric_limits<double>::epsilon()*std::max(1.,end);
        if(beat.end()<=end+tol) {
            const double event=std::min(end,beat.end());
            if(!(event>t)) throw std::domain_error("invalid cycle time");
            const auto transport=step(model,history,beat,x,t,event,balance,cap,crossings);
            beat=model.next(beat,x);
            if(end-event<=tol) {
                publish(end,transport,true);
                continue;
            }
            publish(event,transport,false);
            t=event;
        }
        const auto transport=step(model,history,beat,x,t,end,balance,cap,crossings);
        publish(end,transport,true);
    }
    return balance;
}
}
