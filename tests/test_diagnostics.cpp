#include <eoncardio0d/diagnostics.hpp>

#include <cmath>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace eon::cardio;
using namespace eon::cardio::diagnostic;
void check(bool ok) { if(!ok) throw std::runtime_error("diagnostics assertion"); }
void close(double a,double b) { check(std::abs(a-b)<1e-12); }

int main() {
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
