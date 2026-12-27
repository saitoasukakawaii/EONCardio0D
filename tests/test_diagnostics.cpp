#include <eoncardio0d/diagnostics.hpp>
#include <eoncardio0d/flow_phases.hpp>
#include <eoncardio0d/pressure_volume.hpp>
#include <eoncardio0d/sampled_signal.hpp>

#include <cmath>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace eon::cardio;
using namespace eon::cardio::diagnostic;
void check(bool ok) { if(!ok) throw std::runtime_error("diagnostics assertion"); }
void close(double a,double b) { check(std::abs(a-b)<1e-12); }

template<class Error=std::invalid_argument,class Op>
void fails(Op operation) {
    try { operation(); } catch(const Error&) { return; }
    throw std::runtime_error("invalid observation accepted");
}

void observations() {
    const double bad=std::numeric_limits<double>::infinity();
    SampledSignal s;
    fails([&]{ (void)s.summary(); });
    fails([&]{ s.append(bad,0); });
    s.append(-1,0);
    fails([&]{ s.append(-1,1); });
    s.append(-.75,4);
    s.append(0,0);
    s.append(2,0);
    const auto a=s.summary();
    close(a.duration_s,3);
    close(a.sample_mean,1);
    close(a.integral,2);
    close(a.time_mean,2./3);
    close(a.positive_integral,2);
    close(a.negative_integral,0);
    check(a.points==4 && !a.repeated_intervals);

    SampledSignal event(TimeOrder::allow_repeated);
    event.append(0,5);
    event.append(0,-2);
    fails([&]{ (void)event.summary(); });
    event.append(4,6);
    event.append(4,-10);
    event.append(5,-2);
    fails([&]{ event.append(4,1); });
    fails([&]{ event.append(6,bad); });
    const auto b=event.summary();
    check(b.points==5 && b.repeated_intervals==2);
    close(b.sample_mean,-.6);
    close(b.time_mean,.4);
    close(b.positive_integral,9);
    close(b.negative_integral,7);
    close(b.integral,2);

    SampledSignal large;
    large.append(0,1.e308);
    large.append(1,-1.e308);
    const auto c=large.summary();
    close(c.sample_mean,0.);
    close(c.integral,0.);
    close(c.positive_integral/1.e308,.25);
    close(c.negative_integral/1.e308,.25);
    fails<std::overflow_error>([&]{ large.append(10,-1.e308); });
    check(large.summary().points==2);
    SampledSignal tiny;
    tiny.append(0,1e100);
    tiny.append(1,1);
    tiny.append(2,-1e100);
    close(tiny.summary().sample_mean,1./3);

    PressureVolumePath path;
    fails([&]{ (void)path.summary(); });
    path.append(5,50);
    fails([&]{ (void)path.summary(); });
    path.append(5,100);
    path.append(105,100);
    path.append(105,60);
    fails([&]{ path.append(bad,80); });
    fails([&]{ path.append(90,bad); });
    fails<std::overflow_error>([&]{ path.append(1e308,1e308); });
    check(path.size()==4);
    const auto open=path.summary(), chord=path.summary(PathClosure::straight_chord);
    check(!open.loop_work_j && chord.volume_max_step==1 && chord.volume_min_step==0);
    close(open.path_work_j,3950*133.322e-6);
    close(*chord.loop_work_j,4500*133.322e-6);
    path.append(5,50);
    close(path.summary().path_work_j,*chord.loop_work_j);
    check(!path.summary().closure_correction_j);
}

void phase_cases() {
    const double bad=std::numeric_limits<double>::infinity();
    fails([&]{ (void)FlowPhases(bad); });
    FlowPhases line(1.);
    fails([&]{ (void)line.summary(); });
    fails([&]{ line.append(1,100,2); });
    line.append(0,120,-3);
    fails([&]{ line.append(0,100,2); });
    fails([&]{ line.append(4,bad,10); });
    fails([&]{ line.append(4,80,bad); });
    fails([&]{ (void)line.summary(); });
    line.append(4,80,5);
    const auto m=line.summary();
    check(m.points==2 && !m.repeated_intervals);
    close(m.systole.duration_s,1); close(m.diastole.duration_s,3);
    close(m.systole.mean_pressure_mmhg,115); close(m.diastole.mean_pressure_mmhg,95);
    close(m.systole.forward_ml,0); close(m.systole.reverse_ml,2);
    close(m.diastole.reverse_ml,.25); close(m.diastole.forward_ml,6.25);
    close(m.mean_ml_s,1); close(m.pulsatility_index.value(),8);
    close(m.diastolic_systolic_ratio.value(),3.25);
    close(m.diastolic_filling_pct.value(),650./8.5);
    close(m.diastolic_resistance_index.value(),95.*2*3/(115*6.5));

    FlowPhases jump(-2,TimeOrder::allow_repeated);
    jump.append(-4,70,1);
    jump.append(-2,70,1);
    fails([&]{ (void)jump.summary(); });
    jump.append(-2,105,-2);
    jump.append(-1,105,-2);
    const auto j=jump.summary();
    check(j.points==4 && j.repeated_intervals==1 && !j.pulsatility_index);
    close(j.mean_ml_s,0); close(j.diastolic_filling_pct.value(),50);
    close(j.diastolic_resistance_index.value(),.75);

    // Products involving two large or two tiny signals must cancel in DRI.
    for (double k : {1e250,1e-250}) {
        FlowPhases extreme(.25);
        extreme.append(0,k,-k);
        extreme.append(1,k,-k);
        const auto s=extreme.summary();
        close(s.diastolic_resistance_index.value(),1);
        close(s.diastolic_filling_pct.value(),75);
    }
    FlowPhases span(.125);
    span.append(0,80,-1e308);
    span.append(.25,80,1.5e308);
    close(span.summary().pulsatility_index.value(),10.);
}

void pressure_volume_cases() {
    constexpr double unit = 133.322e-6;
    const auto point=[](double p,double v) {
        State y;
        y.p={p};
        y.v={v};
        return y;
    };
    Result r;
    r.converged=true;
    for (double offset : {0., 1e12}) {
        r.beat_start=point(offset+5,offset+40);
        r.beat={point(offset+5,offset+120),point(offset+105,offset+120),
                point(offset+105,offset+40),r.beat_start};
        const auto pv=pressure_volume(r,0);
        close(pv.volume_span_ml,80);
        close(pv.path_work_j,8000*unit);
        close(*pv.loop_work_j,8000*unit);
        close(*pv.closure_correction_j,0);
        std::reverse(r.beat.begin(),r.beat.end()-1);
        close(*pressure_volume(r,0).loop_work_j,-8000*unit);
    }
    // A finite path including an unsampled initial extremum. The chord
    // changes the work, and is omitted entirely for a nonperiodic beat.
    r.beat_start=point(10,10);
    r.beat={point(10,50),point(100,50),point(100,20)};
    const auto finite=pressure_volume(r,0);
    close(finite.volume_min_ml,10);
    close(finite.volume_change_ml,10);
    close(finite.pressure_change_mmhg,90);
    close(finite.path_work_j,2600*unit);
    close(*finite.closure_correction_j,550*unit);
    close(*finite.loop_work_j,3150*unit);
    r.converged=false;
    const auto open=pressure_volume(r,0);
    check(!open.loop_work_j && !open.closure_correction_j);
    close(open.path_work_j,2600*unit);
    r.beat={point(10,50),point(10,35)};
    close(pressure_volume(r,0).path_work_j,-250*unit);
    r.converged=true;
    close(*pressure_volume(r,0).loop_work_j,0);
    auto rejects=[&] {
        try { (void)pressure_volume(r,0); }
        catch (const std::invalid_argument&) { return; }
        throw std::runtime_error("Invalid P-V path accepted");
    };
    r.beat.back().p[0]=std::numeric_limits<double>::quiet_NaN();
    rejects();
    r.beat.pop_back();
    r.beat_start.v.clear();
    rejects();
    r.beat.clear();
    rejects();
}

void chamber_cases() {
    Config cfg;
    cfg.nodes={{"c",Activation::ventricle}};
    cfg.branches={{"i","upstream","c",1},{"o","c","downstream",1}};
    Result r;
    r.dt=1;
    r.beat_start.v={50};
    r.beat_start.p={20};
    auto step=[&](double v,double in,double out) {
        State y;
        y.v={v};
        y.p={30};
        y.q={in,out};
        r.beat.push_back(y);
    };
    step(51,0,-1);
    step(56,5,0);
    step(50,-2,4);
    step(49,-1,0);
    const auto normal=chamber_pressure_volume(cfg,r,0);
    check(normal.balance && normal.volume_max_step==2 && normal.volume_min_step==4);
    close(normal.balance->span_minus_net_ml,4);
    close(normal.balance->inlet_term_ml,3);
    close(normal.balance->outlet_term_ml,1);
    close(normal.balance->seam_ml,0);
    close(normal.balance->residual_ml,0);
    r.beat.clear();
    step(43,-2,5);
    step(48,4,-1);
    step(57,9,0);
    step(53,1,5);
    for (auto& y : r.beat) {
        y.qmean=y.q;
        y.qforward={std::max(y.q[0],0.),std::max(y.q[1],0.)};
        y.q={0,0};
    }
    const auto wrapped=chamber_pressure_volume(cfg,r,0);
    check(wrapped.balance && wrapped.volume_max_step==3 && wrapped.volume_min_step==1);
    close(wrapped.balance->span_minus_net_ml,5);
    close(wrapped.balance->inlet_term_ml,1);
    close(wrapped.balance->outlet_term_ml,1);
    close(wrapped.balance->seam_ml,3);
    close(wrapped.balance->residual_ml,0);
    cfg.branches.push_back({"extra","c","elsewhere",1});
    check(!chamber_pressure_volume(cfg,r,0).balance);
    cfg.branches.pop_back();
    cfg.diaphragms.push_back({"coupling","a","c",1.,.001,1.,.1,0.,0.});
    check(!chamber_pressure_volume(cfg,r,0).balance);
    cfg.diaphragms.clear();
    cfg.nodes[0].activation=Activation::passive;
    check(!chamber_pressure_volume(cfg,r,0).balance);
}

int main() {
    phase_cases();
    observations();
    pressure_volume_cases();
    chamber_cases();
    const std::vector<double> t{0,1,2,3,4,5};
    auto ev=crossings(t,{-1,0,0,2,0,2},"q");
    check(ev.size()==1 && ev[0].kind=="q_up"); close(ev[0].time_s,1);
    close(ev[0].left_s,0); close(ev[0].right_s,3);
    check(crossings(t,{-1,0,-1,0,-1,0},"q").empty());
    ev=crossings({0,2},{2,-6},"q");
    check(ev.size()==1 && ev[0].kind=="q_down"); close(ev[0].time_s,.5);
    close(negative_duration({0,2},{2,-6}),1.5);
    close(negative_duration({0,1,2,3},{0,-1,0,0}),2);
    ev=opening_events({0,1,2,3},{0,.5,1,0},0,1,.01);
    check(ev.size()==4 && ev[0].kind=="lift_off_threshold" &&
          ev[1].kind=="upper_stop_threshold" && ev[2].kind=="leave_upper_stop_threshold" &&
          ev[3].kind=="lower_stop_threshold");
    close(ev[0].time_s,.02); close(ev[3].time_s,2.99);

    Config c;
    Node a,b; a.name="A"; b.name="B"; c.nodes={a,b};
    Branch e; e.name="valve"; e.from="A"; e.to="B"; e.kp=1; e.stop=1; c.branches={e};
    Result r; r.dt=.1; r.beat.resize(3);
    r.beat[0].p={0,1}; r.beat[1].p={1,0}; r.beat[2].p={0,1};
    r.beat[0].q={-2}; r.beat[1].q={2}; r.beat[2].q={-1};
    r.beat[0].motion={0,0}; r.beat[1].motion={1,0}; r.beat[2].motion={0,0};
    for(auto& s:r.beat) { s.qmean={1}; s.qforward={3}; }
    auto d=valves(c,r,.01);
    check(d.size()==1 && d[0].events.size()==8);
    close(d[0].transport.forward_ml,.9); close(d[0].transport.reverse_ml,.6);
    close(d[0].transport.net_ml,.3);
    close(*d[0].maximum_opening,1); close(*d[0].maximum_opening_time_s,.2);
    // BE uses accepted endpoint fluxes, not trapezoidal integration.
    for(auto& s:r.beat) { s.qmean.clear(); s.qforward.clear(); }
    auto x=transport(r,0); close(x.forward_ml,.2); close(x.reverse_ml,.3); close(x.net_ml,-.1);
    r.beat[0].qmean={1};
    bool rejected=false; try { (void)transport(r,0); } catch(const std::invalid_argument&) { rejected=true; }
    check(rejected);
    rejected=false; try { (void)crossings({0,0},{-1,1},"x"); } catch(const std::invalid_argument&) { rejected=true; }
    check(rejected);
    // Check mixed motion ordering (leaflet pair, diaphragm pair, Mynard fraction).
    c.diaphragms.resize(1);
    Branch w; w.name="mynard"; w.from="B"; w.to="A"; w.dynamic_valve=MynardValve{}; c.branches.push_back(w);
    for(auto& s:r.beat) {s.q={1,2};s.qmean.clear();s.qforward.clear();s.motion={.2,0,.3,0,.7};}
    d=valves(c,r,.01); check(d.size()==2); close(*d[1].maximum_opening,.7);
    std::cout<<"diagnostics synthetic checks passed\n";
}
