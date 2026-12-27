#pragma once

#include <eoncardio0d/core.hpp>

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>
#include <utility>

namespace eon::cardio {

// Non-invasive postprocessing. Events are estimates from accepted samples,
// not solver root locations or impact impulses. No phase wrapping is assumed.
struct SampleEvent {
    std::string kind;
    double time_s, left_s, right_s;
};
struct Transport {
    double forward_ml = 0, reverse_ml = 0, net_ml = 0;
};
struct ValveDiagnostic {
    std::string name;
    Transport transport;
    std::string opening_coordinate; // radians, fraction, or unavailable
    std::vector<SampleEvent> events;
    std::optional<double> maximum_opening, maximum_opening_time_s;
    std::optional<double> reverse_duration_sampled_s;
};

namespace diagnostic {
inline void require(bool condition, const char* message) {
    if (!condition) throw std::invalid_argument(message);
}
inline void check_series(const std::vector<double>& t, const std::vector<double>& y) {
    require(t.size() == y.size() && !t.empty(), "invalid event series dimensions");
    for (std::size_t i=0; i<t.size(); ++i) {
        require(std::isfinite(t[i]) && std::isfinite(y[i]), "nonfinite event sample");
        if (i) require(t[i]>t[i-1], "non-increasing event time");
    }
}

// Exact zeros are treated as a plateau. A touch without a sign reversal is
// not a crossing. The first zero is reported only after reversal is observed.
inline std::vector<SampleEvent> crossings(const std::vector<double>& t,
        const std::vector<double>& y, const std::string& prefix) {
    check_series(t,y);
    std::vector<SampleEvent> out;
    std::optional<std::size_t> previous;
    for (std::size_t i=0; i<y.size(); ++i) {
        if (y[i]==0) continue;
        if (previous && ((y[*previous]<0)!=(y[i]<0))) {
            const auto j=*previous;
            const double a=std::abs(y[j]), b=std::abs(y[i]);
            const double scale=std::max(a,b);
            const double fraction=(a/scale)/(a/scale+b/scale);
            const double time=i==j+1 ? t[j]+(t[i]-t[j])*fraction : t[j+1];
            out.push_back({prefix+(y[i]>0?"_up":"_down"),time,t[j],t[i]});
        }
        previous=i;
    }
    return out;
}

// Duration of negative flow under piecewise-linear interpolation of accepted
// endpoint samples. Deliberately excludes the unobserved initial interval.
inline double negative_duration(const std::vector<double>& t, const std::vector<double>& q) {
    check_series(t,q);
    double duration=0;
    for (std::size_t i=1; i<t.size(); ++i) {
        const double a=q[i-1], b=q[i], dt=t[i]-t[i-1];
        if (a<=0 && b<=0) { if (a<0 || b<0) duration+=dt; }
        else if (a<0 || b<0) {
            const double scale=std::max(std::abs(a),std::abs(b));
            duration+=dt*((a<0?std::abs(a):std::abs(b))/scale)/
                (std::abs(a)/scale+std::abs(b)/scale);
        }
    }
    return duration;
}

inline Transport transport(const Result& result, std::size_t branch) {
    require(std::isfinite(result.dt) && result.dt>0 && !result.beat.empty(), "invalid transport time");
    Transport out;
    for (const auto& y:result.beat) {
        require(branch<y.q.size(), "missing branch flow");
        // RK4 and waveform-driven BE store both signed and positive step
        // means. Ordinary BE uses the endpoint as the discrete step flux.
        require(y.qmean.empty()==y.qforward.empty(), "incomplete stage flux evidence");
        const double net=y.qmean.empty()?y.q[branch]:y.qmean.at(branch);
        const double pos=y.qforward.empty()?std::max(0.0,net):y.qforward.at(branch);
        require(std::isfinite(net)&&std::isfinite(pos), "nonfinite transport");
        const double limit=64*std::numeric_limits<double>::epsilon()*
            std::max({1.0,std::abs(net),std::abs(pos)});
        require(pos>=-limit && pos-net>=-limit,"inconsistent signed/positive flux evidence");
        out.forward_ml+=result.dt*std::max(0.0,pos);
        out.reverse_ml+=result.dt*std::max(0.0,pos-net);
        out.net_ml+=result.dt*net;
    }
    require(std::isfinite(out.forward_ml)&&std::isfinite(out.reverse_ml)&&
            std::isfinite(out.net_ml),"transport overflow");
    return out;
}

inline std::vector<SampleEvent> opening_events(const std::vector<double>& t,
        const std::vector<double>& y, double lo, double hi, double relative_tol) {
    check_series(t,y);
    require(std::isfinite(lo)&&std::isfinite(hi)&&hi>lo&&
            std::isfinite(relative_tol)&&relative_tol>0&&relative_tol<0.5,
            "invalid opening coordinate limits");
    const double low=lo+(hi-lo)*relative_tol, high=hi-(hi-lo)*relative_tol;
    const auto classify=[&](double x) { return x<=low?0:(x>=high?2:1); };
    std::vector<SampleEvent> out;
    for (std::size_t i=0;i<y.size();++i) {
        require(y[i]>=lo-(hi-lo)*relative_tol && y[i]<=hi+(hi-lo)*relative_tol,
                "opening sample outside configured limits");
        if (!i) continue;
        const int a=classify(y[i-1]), b=classify(y[i]);
        const auto add=[&](const char* kind,double threshold) {
            const double f=std::clamp((threshold-y[i-1])/(y[i]-y[i-1]),0.0,1.0);
            out.push_back({kind,t[i-1]+f*(t[i]-t[i-1]),t[i-1],t[i]});
        };
        if (a==0 && b>0) add("lift_off_threshold",low);
        if (a<2 && b==2) add("upper_stop_threshold",high);
        if (a==2 && b<2) add("leave_upper_stop_threshold",high);
        if (a>0 && b==0) add("lower_stop_threshold",low);
    }
    return out;
}

inline std::vector<ValveDiagnostic> valves(const Config& cfg, const Result& result,
                                          double opening_relative_tol=1e-6) {
    require(std::isfinite(result.dt)&&result.dt>0&&!result.beat.empty(),"invalid result time");
    require(std::isfinite(opening_relative_tol)&&opening_relative_tol>0&&
            opening_relative_tol<0.5,"invalid opening relative tolerance");
    std::vector<double> t(result.beat.size());
    for (std::size_t i=0;i<t.size();++i) t[i]=static_cast<double>(i+1)*result.dt;
    std::size_t leaflet=0, zeta=2*cfg.diaphragms.size();
    for (const auto& b:cfg.branches) if (b.kp>0) zeta+=2;
    auto node_index=[&](const std::string& name) {
        const auto it=std::find_if(cfg.nodes.begin(),cfg.nodes.end(),
            [&](const Node& n){return n.name==name;});
        require(it!=cfg.nodes.end(),"unknown valve node");
        return static_cast<std::size_t>(it-cfg.nodes.begin());
    };
    std::vector<ValveDiagnostic> out;
    for (std::size_t j=0;j<cfg.branches.size();++j) {
        const auto& b=cfg.branches[j];
        std::optional<std::size_t> motion;
        double lo=0,hi=1;
        std::string coordinate="unavailable";
        if (b.kp>0) { motion=leaflet; leaflet+=2; lo=b.min_angle; hi=b.stop; coordinate="rad"; }
        if (b.dynamic_valve) { motion=zeta++; coordinate="fraction"; lo=0; hi=1; }
        if (!b.valve && b.cq<=0 && !motion) continue;
        ValveDiagnostic d;
        d.name=b.name; d.opening_coordinate=coordinate;
        d.transport=transport(result,j);
        const auto a=node_index(b.from), c=node_index(b.to);
        std::vector<double> dp,q,opening;
        for (const auto& y:result.beat) {
            dp.push_back(y.p.at(a)-y.p.at(c));
            q.push_back(y.q.at(j));
            if (motion) opening.push_back(y.motion.at(*motion));
        }
        auto append=[&](const std::vector<SampleEvent>& events) {
            d.events.insert(d.events.end(),events.begin(),events.end());
        };
        append(crossings(t,dp,"pressure_zero"));
        append(crossings(t,q,"flow_zero"));
        d.reverse_duration_sampled_s=negative_duration(t,q);
        if (motion) {
            append(opening_events(t,opening,lo,hi,opening_relative_tol));
            const auto it=std::max_element(opening.begin(),opening.end());
            d.maximum_opening=*it;
            d.maximum_opening_time_s=t[static_cast<std::size_t>(it-opening.begin())];
        }
        std::stable_sort(d.events.begin(),d.events.end(),
            [](const SampleEvent& a0,const SampleEvent& b0){return a0.time_s<b0.time_s;});
        out.push_back(std::move(d));
    }
    return out;
}
} // namespace diagnostic
} // namespace eon::cardio
