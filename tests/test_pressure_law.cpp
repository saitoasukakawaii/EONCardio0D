#include <eoncardio0d/transient.hpp>
#include <eoncardio0d/rcr.hpp>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
using namespace eon::cardio;

void close(double a, double b, double tolerance=1e-9) {
    if (!std::isfinite(a) || std::abs(a-b)>tolerance)
        throw std::runtime_error("Incorrect pressure law response");
}
template<class Error, class F> void reject(F operation) {
    try { operation(); } catch (const Error&) { return; }
    throw std::runtime_error("Expected rejection");
}

Config test_circuit() {
    Config cfg;
    cfg.rk4=true;
    cfg.nodes={{"S",Activation::pressure_law,0,0,5},{"P",Activation::pressure}};
    cfg.nodes[0].pressure_law=[](double t, double v) { return WallResponse{v+t,1}; };
    cfg.branches={{"out","S","P",1}};
    return cfg;
}

void absolute_time() {
    const auto cfg=test_circuit();
    const auto summary=stream_transient(cfg, {{.25,50,{}},{1.,200,{}}}, [](const auto& sample) {
        const double t=sample.time_s;
        const double v=4*std::exp(-t)+1-t; // dV/dt = -V - t, V(0) = 5
        close(sample.state.v[0],v);
        close(sample.state.p[0],v+t);
        close(sample.state.q[0],v+t);
        close(sample.external_net_ml,v-5);
    });
    close(summary.volume_max_residual_ml,0);
    close(summary.initial.p[0],5);
    close(summary.sample_count,250);
    const Network net(cfg);
    close(net.step(.005,.005,net.initial()).p[0],1+4*std::exp(-.005));
    auto split=cfg;
    split.hr=60;
    split.rk4_substeps=4;
    // The callback still sees elapsed time after the first period.
    const Network subdivided(split);
    const auto state=subdivided.step(2.01,.01,subdivided.initial());
    close(state.v[0],6*std::exp(-.01)+1-2.01);
    close(state.p[0],state.v[0]+2.01);
}

void nonlinear() {
    auto cfg=test_circuit();
    cfg.nodes[0].pressure_law=[](double, double v) { return WallResponse{v*v,2*v}; };
    const auto result=simulate_transient(cfg, {{1.,1000,{}}});
    close(result.samples.back().state.v[0],5./6);
    close(result.samples.back().state.p[0],25./36);
    // A custom wall is not a linear RCR even for linear-looking initial data.
    cfg.nodes.push_back({"J",Activation::junction});
    cfg.branches.push_back({"in","J","S",1});
    if (periodic_rcr(Network(cfg))) throw std::runtime_error("Unexpected RCR shortcut");
}

void valve_contact() {
    Config c;
    c.rk4=true;
    c.nodes={{"A",Activation::pressure},{"B",Activation::pressure}};
    c.nodes[1].pext=1;
    c.branches={{"valve","A","B",0,1,0,.25,true}};
    const Network regular(c);
    const auto closed=regular.step(1,1,regular.initial());
    close(closed.q[0],0); close(closed.qmean[0],.125);
    if (!closed.motion.empty()) throw std::runtime_error("Unexpected valve coordinate");
    auto& branch=c.branches[0];
    branch.stage_only_contact=true;
    const Network retained(c);
    // RK4 stage flows .25,0,.25,0. The integrated coordinate has crossed
    // the stop, while mass and all physical outputs use projected flow.
    const auto start=retained.initial();
    close(start.motion.at(0),.25);
    const auto contact=retained.step(1,1,start);
    close(contact.motion[0],-.25);
    close(contact.q[0],0); close(contact.qmean[0],.125); close(contact.qforward[0],.125);
    auto invalid=contact;
    invalid.motion[0]=1;
    reject<std::invalid_argument>([&]{ retained.step(2,1,invalid); });
    reject<std::invalid_argument>([&]{ retained.step(2,1,closed); });
    // Restart with the same topology and reversed pressure difference.
    c.nodes[0].pext=1; c.nodes[1].pext=0;
    const auto released=Network(c).step(2,1,contact);
    close(released.q[0],.75); close(released.motion[0],.75);
    close(released.qmean[0],7./24); close(released.qforward[0],7./24);
    branch.stage_only_contact=false;
    const auto projected=Network(c).step(2,1,closed);
    close(projected.q[0],1); close(projected.qmean[0],.5);
    branch.stage_only_contact=true;
    c.rk4=false;
    reject<std::invalid_argument>([&]{ (void)Network(c); });
    c.rk4=true; branch.valve=false;
    reject<std::invalid_argument>([&]{ (void)Network(c); });
    branch.valve=true; branch.l=0; branch.r=1; branch.qinit=0;
    reject<std::invalid_argument>([&]{ (void)Network(c); });
}

void guards() {
    const auto cfg=test_circuit();
    auto invalid=[](const Config& c) {
        reject<std::invalid_argument>([&] { (void)Network(c); });
    };
    auto bad=cfg;
    bad.rk4=false; invalid(bad);
    bad=cfg; bad.nodes[0].pressure_law={}; invalid(bad);
    bad=cfg; bad.nodes[0].pext=2; invalid(bad);
    bad=cfg; bad.nodes[0].vinit=-1; invalid(bad);
    bad=cfg; bad.nodes[1].pressure_law=bad.nodes[0].pressure_law; invalid(bad);
    bad=cfg; bad.nodes[1].allow_negative_tangent=true; invalid(bad);
    bad=cfg; bad.boundaries={{"S",BoundaryKind::reference,{{0,1},{.8,1}}}}; invalid(bad);
    const double nan=std::numeric_limits<double>::quiet_NaN();
    for (WallResponse r : {WallResponse{nan,1}, {5,nan}, {5,-2}}) {
        bad=cfg;
        bad.nodes[0].pressure_law=[r](double, double) { return r; };
        reject<std::domain_error>([&] { (void)Network(bad).initial(); });
    }
    bad.nodes[0].allow_negative_tangent=true;
    bad.nodes[0].pressure_law=[](double, double v) { return WallResponse{-10*v,-10}; };
    const Network signed_wall(bad);
    const auto initial=signed_wall.initial();
    close(initial.p[0],-50);
    close(signed_wall.step(.001,.001,initial).v[0],5*std::exp(.01));
    reject<std::runtime_error>([&] { signed_wall.step(.4,.4,initial); });
    // Exceptions from a trial stage must leave the caller's state unchanged.
    bad.nodes[0].pressure_law=[](double t, double v) {
        if (t>0) throw std::out_of_range("domain");
        return WallResponse{v,1};
    };
    const Network net(bad);
    auto start=net.initial();
    reject<std::out_of_range>([&] { net.step(.01,.01,start); });
    close(start.v[0],5); close(start.p[0],5);
}
} // namespace

int main() try {
    absolute_time();
    nonlinear();
    valve_contact();
    guards();
    std::cout << "Storage pressure laws and RK4 stage checks passed\n";
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
