#include <eoncardio0d/transient.hpp>
#include <eoncardio0d/rcr.hpp>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>

namespace {
using namespace eon::cardio;
using Kind = BoundaryKind;

void check(double actual, double expected, double tol = 1e-9) {
    if (!std::isfinite(actual) || std::abs(actual - expected) > tol)
        throw std::runtime_error("Waveform mismatch: " + std::to_string(actual) +
                                 " vs " + std::to_string(expected));
}

template<class Run> void rejects(Run run) {
    try { run(); } catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("Accepted an invalid periodic boundary");
}

Config circuit(bool rk4) {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    cfg.steps_per_cycle = 100;
    cfg.max_cycles = 2;
    cfg.nodes = {{"up", Activation::pressure}, {"out", Activation::pressure},
                 {"pump", Activation::junction}, {"store", Activation::passive, .5, 0, 20}};
    cfg.nodes[0].pext = -17;
    cfg.nodes[2].qsource = -23;
    cfg.nodes[3].pext = 3;
    cfg.branches = {{"bypass", "up", "out", 1}, {"feed", "pump", "store", 1}};
    cfg.boundaries = {{"up", Kind::pressure, {{0,80}, {.5,100}, {1,80}}},
                      {"pump", Kind::flow, {{0,5}, {.5,15}, {1,5}}},
                      {"store", Kind::injection, {{0,-3}, {.5,1}, {1,-3}}},
                      {"store", Kind::reference, {{0,4}, {.5,-2}, {1,4}}}};
    return cfg;
}

void stages(bool rk4) {
    auto cfg = circuit(rk4);
    const auto result = simulate(cfg);
    const auto initial = Network(cfg).initial();
    check(initial.p[0], 80);
    check(initial.p[3], 17);
    check(initial.q[1], 5);
    check(result.boundary_net_ml, 18);
    check(result.volume_max_drift, 0);
    // A bypass between two prescribed pressures never changes storage.
    double v = 20, previous = 0;
    for (std::size_t i = 1; i <= 200; ++i) {
        const double x = std::abs(static_cast<double>(i % 100)-50)/50;
        const double a = 1-x;
        const double stage = rk4 ? .5*(previous+a) : a;
        v += .01*(2+14*stage);
        previous = a;
        if (i <= 100) continue;
        const auto& y = result.beat.at(i-101);
        check(y.p[0], 80+20*a);
        check(y.q[0], 80+20*a);
        check(y.q[1], 5+10*a);
        check(y.v[3], v);
        check(y.p[3], .5*v+7-6*a);
        check(y.p[2], y.p[3]+5+10*a);
        if (rk4) check(y.qmean[1], 5+10*stage);
    }
    const auto run = stream_transient(cfg, {{.25, 25, {}}, {1.75, 175, {{"out", 3}}}},
        [](const auto& sample) { check(sample.volume_residual_ml, 0); });
    check(run.last.external_net_ml, 18);
    check(run.last.state.v[3], 38);
    check(run.last.state.q[0], 77);
    rejects([&] { simulate_transient(cfg, {{1, 100, {{"pump", 7}}}}); });
    rejects([&] { simulate_transient(cfg, {{1, 100, {{"up", 7}}}}); });
    cfg.boundaries.pop_back();
    const auto no_reference = simulate(cfg);
    check(no_reference.beat.back().v[3], v);
    check(no_reference.beat.back().p[3], .5*v+3);
}

void injection_and_viscosity(bool rk4) {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    cfg.nodes = {{"S", Activation::passive, 1, 0, 10}};
    cfg.nodes.front().s = .3;
    cfg.boundaries = {{"S", Kind::injection, {{0,2},{.5,6},{1,2}}}};
    const Network net(cfg);
    const auto initial = net.initial();
    check(initial.p[0], 10.6);
    const auto y = net.step(.5, .5, initial);
    check(y.v[0], rk4 ? 12 : 13);
    check(y.p[0], y.v[0] + 1.8);
}

Config transfer(bool rk4) {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    cfg.steps_per_cycle = 2;
    cfg.max_cycles = 2;
    cfg.nodes = {{"A", Activation::passive, 1, 0, 20}, {"B", Activation::passive, 2, 0, 30}};
    cfg.nodes[0].s = .3;
    cfg.branches = {{"drive", "A", "B"}};
    cfg.branches[0].prescribed_flow = true;
    cfg.boundaries = {{"drive", Kind::transfer, {{0,-2}, {.25,6}, {1,-2}}}};
    return cfg;
}

void bidirectional(bool rk4) {
    auto cfg = transfer(rk4);
    const Network net(cfg);
    auto start = net.initial();
    check(start.q[0], -2);
    check(start.p[0], 20.6);
    start.q[0] = 1234; // an algebraic source never inherits momentum
    // Linear ramps cross zero at 1/16 and 13/16. The prescribed
    // contribution integrates exactly even in one two-beat step.
    const double positive = 2.25, negative = .25;
    const auto y = net.step(2, 2, start);
    check(y.q[0], -2);
    check(y.qforward.at(0), positive);
    check(y.qmean.at(0), positive-negative);
    check(y.v[0], 20-2*(positive-negative));
    check(y.v[1], 30+2*(positive-negative));
    check(y.p[0], y.v[0]+.6);
    const auto result = simulate(cfg);
    check(result.beat.back().v[0], 16);
    check(result.beat.back().v[1], 34);
    check(result.boundary_net_ml, 0, 0);
    check(result.volume_max_drift, 0);
    // A node can share a name with a branch. A scalar override still
    // owns the pressure port, and only this crossing changes inventory.
    cfg.nodes.push_back({"drive", Activation::pressure});
    cfg.branches.push_back({"port", "drive", "A"});
    cfg.branches.back().prescribed_flow = true;
    cfg.boundaries.insert(cfg.boundaries.begin(), {"port", Kind::transfer, {{0,3},{1,3}}});
    const auto run = simulate_transient(cfg, {{.5, 1, {}}, {.5, 1, {{"drive", 47}}}});
    const auto& sample = run.samples.back();
    check(sample.state.p[2], 47);
    check(sample.external_net_ml, 3);
    check(sample.state.v[0]+sample.state.v[1], 53);
    check(sample.state.p[0], sample.state.v[0]+1.5);
    check(run.volume_max_residual_ml, 0);
}

void subdivisions() {
    auto cfg = transfer(true);
    // Add an unprescribed storage-to-storage branch so that all stages,
    // including those before and after the off-grid knot, affect the result.
    cfg.branches.push_back({"return", "B", "A", 2, .4});
    cfg.boundaries.push_back({"A", Kind::injection, {{0,1}, {.15,-3}, {.81,5}, {1,1}}});
    cfg.rk4_substeps = 7;
    auto fine = cfg;
    fine.steps_per_cycle *= cfg.rk4_substeps;
    fine.rk4_substeps = 1;
    const auto y = simulate(cfg);
    const auto ref = simulate(fine);
    check(y.beat.size(), 2, 0);
    check(y.volume_max_drift, 0);
    check(y.boundary_net_ml, ref.boundary_net_ml);
    for (std::size_t i = 0; i < 2; ++i) {
        const auto& b = y.beat.at(i);
        const auto& end = ref.beat.at(7*i+6);
        for (std::size_t j = 0; j < 2; ++j) {
            check(b.v[j], end.v[j], 1.e-12);
            check(b.p[j], end.p[j], 1.e-12);
            check(b.q[j], end.q[j], 1.e-12);
            double mean = 0, forward = 0;
            for (std::size_t k = 0; k < 7; ++k) {
                mean += ref.beat[7*i+k].qmean.at(j)/7;
                forward += ref.beat[7*i+k].qforward.at(j)/7;
            }
            check(b.qmean.at(j), mean, 1.e-12);
            check(b.qforward.at(j), forward, 1.e-12);
        }
    }
    const Network net(cfg);
    auto old = net.initial();
    rejects([&] { (void)net.step(1.e14, 1, old); });
    cfg.rk4 = false;
    rejects([&] { (void)Network(cfg); });
    cfg.rk4 = true;
    cfg.rk4_substeps = 0;
    rejects([&] { (void)Network(cfg); });
}

void shifted_clock() {
    // h is resolved, but t - (t - h) differs from h by almost 0.1%.
    // Both a constant source and a narrow ramp must retain their area.
    constexpr double t = 1.e12, h = .01;
    for (bool rk4 : {false, true}) {
        for (int parts : {1,2}) {
            if (!rk4 && parts != 1) continue;
            auto cfg = transfer(rk4);
            cfg.rk4_substeps = parts;
            cfg.boundaries[0].samples = {{0,3},{1,3}};
            const Network uniform(cfg);
            auto y = uniform.step(t,h,uniform.initial());
            check(y.qmean[0],3,1.e-12);
            check(y.qforward[0],3,1.e-12);
            check(y.v[0],20-3*h,1.e-12);
            check(y.v[1],30+3*h,1.e-12);
            // Triangle entirely within the final 10 ms. Off-grid peak
            // followed by a sign change on a line and a periodic seam.
            cfg.boundaries[0].samples = {{0,-2},{.99,-2},{.993,4},{.999,-2},{1,-2}};
            const Network pulse(cfg);
            y = pulse.step(t,h,pulse.initial());
            // Excess area .009*6/2 above -2. Positive triangle width .006.
            check(y.q[0],-2);
            check(y.qmean[0],.7,1.e-10);
            check(y.qforward[0],1.2,1.e-10);
            check(y.v[0],20-.007,1.e-11);
            check(y.v[1],30+.007,1.e-11);
            y = pulse.step(t+.125,.135,pulse.initial());
            check(y.qmean[0],(.007-.25)/.135,1.e-10);
            check(y.qforward[0],.012/.135,1.e-10);
        }
    }
}

// Integrate independent linear pieces backwards from the represented
// endpoint. Neither the production cut iterator nor RK stages are used.
void offset_sweep() {
    std::mt19937 engine(2165);
    auto fraction = [&] { return static_cast<double>(engine())/engine.max(); };
    for (int n=0; n<128; ++n) {
        const double t = (n%2 ? 1.e10 : 1.)+fraction();
        auto cfg = transfer(true);
        cfg.hr = 45.+60.*fraction();
        const double period = 60./cfg.hr;
        const double h = (.01+2.2*fraction())*period;
        auto& samples = cfg.boundaries.front().samples;
        samples = {{0,1.5}};
        for (int k=1; k<7; ++k)
            samples.push_back({(k-.4*fraction())*period/7,8*fraction()-4});
        samples.push_back({period,1.5});
        const double end = std::fmod(t,period);
        double net = 0., forward = 0.;
        for (int beat=0; beat<=3; ++beat) {
            for (std::size_t k=1; k<samples.size(); ++k) {
                const auto [l,u] = samples[k-1];
                const auto [r,v] = samples[k];
                const double a = std::max(l, end-h+beat*period);
                const double b = std::min(r, end+beat*period);
                if (a >= b) continue;
                const double p = u+(v-u)*(a-l)/(r-l), q = u+(v-u)*(b-l)/(r-l);
                net += (b-a)*(p+q)/2;
                const double lo = std::min(p,q), hi = std::max(p,q);
                if (lo >= 0) forward += (b-a)*(p+q)/2;
                else if (hi > 0) forward += (b-a)*hi*hi/(2*(hi-lo));
            }
        }
        for (int parts : {0,1,2,7,19}) {
            cfg.rk4 = parts != 0;
            cfg.rk4_substeps = std::max(1,parts);
            const Network network(cfg);
            const auto state = network.step(t,h,network.initial());
            check(state.qmean.at(0),net/h,1.e-10);
            check(state.qforward.at(0),forward/h,1.e-10);
            check(state.v.at(0),20-net,1.e-10);
            check(state.v.at(1),30+net,1.e-10);
        }
    }
}

void invalid_transfers() {
    for (bool rk4 : {false, true}) {
        auto invalid = [&](auto edit) {
            auto bad = transfer(rk4);
            edit(bad);
            rejects([&] { (void)Network(bad); });
        };
        invalid([](Config& c) { c.boundaries.clear(); });
        invalid([](Config& c) { c.boundaries.push_back(c.boundaries[0]); });
        invalid([](Config& c) { c.boundaries[0].name = "Q_drive"; });
        invalid([](Config& c) { c.boundaries[0] = {"A", Kind::injection, {{0,1},{1,1}}}; });
        invalid([](Config& c) { c.branches[0].r = 1; });
        invalid([](Config& c) { c.branches[0].qinit = -2; });
        invalid([](Config& c) { c.branches[0].valve = true; });
        invalid([](Config& c) { c.branches[0].cq = 1; });
        invalid([](Config& c) { c.nodes[1] = {"B", Activation::junction}; });
        invalid([](Config& c) { c.branches[0] = {"drive","A","B",1}; });
    }
}

void invalid() {
    const auto cfg = circuit(false);
    const double inf = std::numeric_limits<double>::infinity();
    for (const auto& wave : std::vector<PeriodicBoundary>{
             {"up", Kind::pressure, {}}, {"up", Kind::pressure, {{0,1}}},
             {"up", Kind::pressure, {{0,1}, {1,1}, {1,1}}},
             {"up", Kind::pressure, {{0,1}, {1,1}, {1+1e-10,1}}},
             {"up", Kind::pressure, {{0,1}, {1,2}}},
             {"up", Kind::pressure, {{0,1}, {.5,inf}, {1,1}}},
             {"up", Kind::pressure, {{0,1}, {inf,1}}},
             {"up", Kind::pressure, {{.1,1}, {1,1}}},
             {"up", Kind::pressure, {{0,1}, {.8,1}}},
             {"up", Kind::flow, {{0,1}, {1,1}}},
             {"pump", Kind::reference, {{0,1}, {1,1}}},
             {"store", Kind::pressure, {{0,1}, {1,1}}},
             {"unknown", Kind::injection, {{0,1}, {1,1}}},
             {"store", static_cast<Kind>(99), {{0,1}, {1,1}}}}) {
        auto bad = cfg;
        bad.boundaries = {wave};
        rejects([&] { (void)Network(bad); });
    }
    auto duplicate = cfg;
    duplicate.boundaries.push_back(cfg.boundaries.front());
    rejects([&] { (void)Network(duplicate); });
    auto rounded = cfg;
    rounded.boundaries[0].samples.back() = {1+1e-10, 80+1e-9};
    const Network net(rounded);
    const auto& end = net.config().boundaries.front().samples.back();
    check(end.time_s, 1, 0);
    check(end.value, 80, 0);
}

void absolute_inputs(bool rk4) {
    constexpr auto absolute = BoundaryClock::absolute;
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    if (rk4) cfg.rk4_substeps = 3;
    cfg.nodes = {{"S", Activation::passive, 1, 0, 20}};
    cfg.nodes[0].s = .3;
    // At most one 9 mL bolus. The 10 ms support includes a periodic wrap
    // and is shorter than every reporting interval.
    cfg.boundaries = {{"S", Kind::injection,
                        {{1.995,0},{1.996,1000},{2.004,1000},{2.005,0}}, absolute},
                      {"S", Kind::reference, {{0,-1},{.5,1},{1,-1}}}};
    rejects([&] { simulate(cfg); });
    const Network net(cfg);
    const auto y = net.step(2, 2, net.initial());
    check(y.v[0], 24.5);
    check(y.p[0], 24.5+300-1);
    const auto z = net.step(4, 2, y);
    check(z.v[0], 29);
    check(z.p[0], 28);
    const auto s = stream_transient(cfg, {{1.8,1,{}},{2.6,1,{}}}, [](const auto& sample) {
        check(sample.external_net_ml, sample.time_s < 1.995 ? 0 : 9);
        check(sample.volume_residual_ml, 0);
    });
    check(s.last.state.v[0], 29);
    check(s.prescribed.size(), 1);
    check(s.prescribed.at(0).requested_ml, 9);
    check(s.prescribed.at(0).applied_ml, 9);
    cfg.boundaries[0].samples = {{0,0},{.1,-20},{.2,0}};
    const auto loss = simulate_transient(cfg, {{3,1,{}}});
    check(loss.samples.back().external_net_ml, -2);
    check(loss.samples.back().state.v[0], 18);
    check(loss.prescribed.at(0).negative_ml, 2);
    check(loss.prescribed.at(0).applied_ml, -2);
    if (rk4) {
        auto excessive = cfg;
        excessive.boundaries[0].samples[1].value = -300;
        try {
            simulate_transient(excessive, {{3,1,{}}});
            throw std::logic_error("Accepted negative storage during withdrawal");
        } catch (const std::runtime_error& error) {
            if (std::string(error.what()).find("Volume at S is -") == std::string::npos) throw;
        }
    }
    auto invalid = cfg;
    for (const double t : {-.1, .1, .11, std::numeric_limits<double>::infinity()}) {
        invalid.boundaries[0].samples[0].time_s = t;
        rejects([&] { Network bad(invalid); });
    }
    invalid = cfg;
    invalid.boundaries[0].clock = static_cast<BoundaryClock>(100);
    rejects([&] { Network bad(invalid); });
    invalid = cfg;
    invalid.boundaries.push_back({"S", Kind::injection, {{0,0},{1,0}}});
    rejects([&] { Network bad(invalid); });

    // Even a single-ULP ramp must integrate with its true midpoint.
    const double end = 1.e12;
    const double prev = std::nextafter(end, 0.);
    const double width = end-prev;
    cfg.rk4_substeps = 1;
    cfg.boundaries.resize(1);
    cfg.boundaries.front().samples = {{prev-width,0},{prev,1/width},{end,0}};
    const Network late(cfg);
    check(late.step(end,.01,late.initial()).v[0],21);
}

void held_ends(bool rk4) {
    constexpr auto absolute = BoundaryClock::absolute;
    auto cfg = circuit(rk4);
    cfg.boundaries = {{"up", Kind::pressure, {{.25,10},{1.25,20}}, absolute},
                      {"pump", Kind::flow, {{.25,5},{1.25,9}}, absolute},
                      {"store", Kind::reference, {{.25,0},{1.25,4}}, absolute}};
    const Network net(cfg);
    const auto y = net.step(.75,.75,net.initial());
    check(y.p[0],15);
    check(y.q[1],7);
    check(y.p[3],.5*y.v[3]+5);
    const auto z = net.step(2.75,2,y);
    check(z.p[0],20);
    check(z.q[1],9);
    check(z.p[3],.5*z.v[3]+7);
    auto pump = transfer(rk4);
    pump.boundaries = {{"drive", Kind::transfer, {{.25,-2},{1.25,6}}, absolute}};
    const Network two(pump);
    const auto end = two.step(2,2,two.initial());
    check(end.q.at(0),6);
    check(end.qforward.at(0)*2,2.25+.75*6);
    check(end.qmean.at(0)*2,6);
    check(end.v[0],14);
    check(end.v[1],36);
}

void rcr_scope() {
    Config cfg;
    cfg.hr = 60;
    cfg.nodes = {{"sink", Activation::pressure}, {"load", Activation::passive, .5, 0, 4, 2, 3},
                 {"source", Activation::junction}};
    cfg.nodes[0].pext = 5;
    cfg.nodes[2].qsource = 2;
    // Reversing branch declarations merely reverses the signed output.
    cfg.branches = {{"rd", "sink", "load", 2}, {"rp", "load", "source", .1}};
    auto ref = periodic_rcr(Network(cfg)).value();
    auto transient = cfg;
    transient.boundaries = {{"load", Kind::injection, {{0,0},{2,1}}, BoundaryClock::absolute}};
    if (periodic_rcr(Network(transient))) throw std::runtime_error("Transient RCR shortcut");
    rejects([&] { initialize_periodic_rcr(transient); });
    check(ref.storage_pressure_at_zero_mmhg, 9);
    check(ref.inlet_mean_mmhg, 9.2);
    check(ref.storage_volume_at_zero_ml, 14);
    check(ref.asymptotic_to_cyclic_ratio, 1/std::expm1(.25));
    rejects([&] { (void)ref.cycle_error(1); });
    const auto e = ref.cycle_error(7);
    check(e.endpoint_transient_mmhg,-5*std::exp(-7*.25));
    check(e.mean_gap_mmhg/e.mean_change_mmhg,ref.asymptotic_to_cyclic_ratio);
    check(e.mean_gap_mmhg,20*(std::exp(-6*.25)-std::exp(-7*.25)));
    initialize_periodic_rcr(cfg);
    check(cfg.nodes[1].vinit, 14);
    check(simulate(cfg).cycles, 2);
    auto bad = cfg;
    bad.branches[0].k = .001;
    rejects([&] { initialize_periodic_rcr(bad); });
    check(bad.nodes[1].vinit, 14);
    bad = cfg;
    bad.nodes[1].s = .01;
    rejects([&] { initialize_periodic_rcr(bad); });
    bad = cfg;
    bad.nodes[2].qsource = -10;
    try {
        initialize_periodic_rcr(bad);
        throw std::runtime_error("Accepted negative periodic volume");
    } catch (const std::domain_error&) {}
    check(bad.nodes[1].vinit, 14);

    // Exercise the small-argument quadrature with a zero-endpoint pulse.
    cfg.nodes[1].ep = 2e-10;
    cfg.boundaries = {{"source", Kind::flow, {{0,0}, {.5,2}, {1,0}}}};
    ref = periodic_rcr(Network(cfg)).value();
    check(ref.storage_pressure_at_zero_mmhg, 7, 1e-12);
}

void four_input_rcr(bool rk4) {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    cfg.steps_per_cycle = 71;
    cfg.max_cycles = 3;
    cfg.nodes = {{"sink", Activation::pressure}, {"load", Activation::passive, .5, 0, 4, 2, 3},
                 {"source", Activation::junction}};
    cfg.branches = {{"rd", "load", "sink", 2}, {"rp", "source", "load", .1}};
    // A constant counter-pressure changes volume but not intraluminal
    // pressure. Injection discharges through Rd without crossing Rp.
    cfg.nodes[0].pext = 5;
    cfg.nodes[2].qsource = 2;
    cfg.boundaries = {{"load", Kind::injection, {{0,1},{1,1}}},
                      {"load", Kind::reference, {{0,-4},{1,-4}}}};
    const auto constant = periodic_rcr(Network(cfg)).value();
    check(constant.storage_pressure_at_zero_mmhg, 11);
    check(constant.inlet_mean_mmhg, 11.2);
    check(constant.storage_volume_at_zero_ml, 26);
    check(constant.initial_storage_offset_mmhg, -11);

    // The sum Pd - wall + Rd*(Q+injection) is a constant despite four
    // distinct channels. The exact volume must stay fixed at every stage.
    cfg.boundaries = {{"load", Kind::reference, {{0,-4},{.29,2},{1,-4}}},
                      {"sink", Kind::pressure, {{0,5},{.29,11},{1,5}}},
                      {"load", Kind::injection, {{0,1},{.71,-2},{1,1}}},
                      {"source", Kind::flow, {{0,2},{.71,5},{1,2}}}};
    const auto ref = periodic_rcr(Network(cfg)).value();
    check(ref.storage_pressure_at_zero_mmhg, 11);
    check(ref.inlet_pressure_at_zero_mmhg, 11.2);
    check(ref.inlet_mean_mmhg, 14.35);
    initialize_periodic_rcr(cfg);
    check(cfg.nodes[1].vinit, 26);
    const auto result = simulate(cfg);
    check(result.volume_max_drift, 0);
    for (const auto& state : result.beat) {
        check(state.v[1], 26);
        check(state.q[0], 3);
    }
}

void small_scales() {
    Config cfg;
    cfg.nodes = {{"J", Activation::junction}, {"C", Activation::passive, 1, 0, 10}};
    cfg.nodes[0].qsource = 2;
    cfg.branches = {{"feed", "J", "C", 1}};
    const Network be(cfg);
    const auto start = be.initial();
    const auto y = be.step(1e-8, 1e-8, start);
    check(y.v[1], 10+2e-8, 1e-14);
    check(y.p[1], y.v[1], 1e-14);
    check(y.q[0], 2, 1e-14);
    cfg.rk4 = true;
    cfg.branches.front().r = 1e-8;
    for (double k : {0., .5}) {
        cfg.branches.front().k = k;
        for (int sign : {1, -1}) {
            auto& b = cfg.branches.front();
            if (sign < 0) std::swap(b.from, b.to);
            const Network rk(cfg);
            const auto state = rk.step(.01, .01, rk.initial());
            check(state.p[0], 10.02+2e-8+4*k);
            check(state.q[0], sign*2, 0);
            check(state.v[1], 10.02);
            check(state.v[0], 0, 0);
            if (sign < 0) std::swap(b.from, b.to);
        }
    }
    // Replacing the current source by a fixed reservoir restores the
    // fast relaxation. It must still trip the explicit stability check.
    cfg.nodes.front().qsource = 0;
    cfg.nodes.front().activation = Activation::pressure;
    cfg.branches.front().k = 0;
    const Network stiff(cfg);
    try { (void)stiff.step(.01, .01, stiff.initial()); }
    catch (const std::runtime_error& e) {
        if (std::string(e.what()).find("stability limit") != std::string::npos) return;
    }
    throw std::runtime_error("Lost the storage relaxation stability check");
}

void between_samples(bool rk4) {
    Config cfg;
    cfg.rk4 = rk4;
    cfg.hr = 60;
    cfg.steps_per_cycle = 4;
    cfg.max_cycles = 2;
    cfg.nodes = {{"pump", Activation::junction}, {"tank", Activation::passive, 1, 0, 10}};
    cfg.branches = {{"feed", "pump", "tank", 1}};
    // Two triangular pulses (+1 mL and -0.5 mL), both missed by a single
    // endpoint or midpoint sample. Each ramp is resolved at its knots.
    cfg.boundaries = {{"pump", Kind::flow, {{0,0}, {.03,0}, {.04,100}, {.05,0},
                                             {.07,0}, {.08,-50}, {.09,0}, {1,0}}}};
    auto result = simulate(cfg);
    const auto& first = result.beat.front();
    check(first.q.front(), 0);
    check(first.qmean.at(0), 2);
    check(first.qforward.at(0), 4);
    check(result.beat.back().v[1], 11);
    check(result.volume_max_drift, 0);
    check(result.boundary_net_ml, 1);
    check(result.converged, false);
    const Network net(cfg);
    auto state = net.step(2, 2, net.initial());
    check(state.v[1], 11);
    check(state.qmean.at(0), .5);
    check(state.qforward.at(0), 1);

    // A reference shift and a direct source have distinct breakpoints.
    cfg.nodes.erase(cfg.nodes.begin());
    cfg.branches.clear();
    cfg.boundaries[0].kind = Kind::injection;
    cfg.boundaries[0].name = "tank";
    cfg.boundaries.push_back({"tank", Kind::reference, {{0,0}, {.33,3}, {.65,0}, {1,0}}});
    auto history = simulate_transient(cfg, {{.125, 1, {}}, {1.875, 3, {}}});
    check(history.samples.size(), 4, 0);
    check(history.samples.front().state.v[0], 10.5);
    check(history.samples.back().state.v[0], 11);
    check(history.samples.back().state.p[0], 11);
    check(history.volume_max_residual_ml, 0);
}

} // namespace

int main() try {
    for (bool rk4 : {false, true}) {
        stages(rk4);
        injection_and_viscosity(rk4);
        absolute_inputs(rk4);
        held_ends(rk4);
        four_input_rcr(rk4);
        between_samples(rk4);
        bidirectional(rk4);
    }
    invalid();
    invalid_transfers();
    subdivisions();
    shifted_clock();
    offset_sweep();
    rcr_scope();
    small_scales();
    std::cout << "Pressure, flow, injection, reference, transfer and stage balance passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
