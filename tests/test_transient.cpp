#include <eoncardio0d/transient.hpp>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>
using namespace eon::cardio;
void close(double a, double b, double tol) {
    if (!std::isfinite(a) || std::abs(a-b)>tol) throw std::runtime_error("Transient comparison failed");
}
void same_state(const State& a, const State& b) {
    for (auto member : {&State::p, &State::v, &State::q, &State::motion, &State::ppc,
                        &State::qmean, &State::qforward})
        if (a.*member != b.*member) throw std::runtime_error("Streaming changed state");
}

void streaming(const Config& cfg, const std::vector<TransientSegment>& segments,
               const TransientResult& history) {
    std::size_t calls = 0;
    auto summary = stream_transient(cfg, segments, [&](const TransientSample& sample) {
        const auto& expected = history.samples.at(calls++);
        same_state(sample.state, expected.state);
        close(sample.time_s, expected.time_s, 0);
        close(sample.external_net_ml, expected.external_net_ml, 0);
        close(sample.volume_residual_ml, expected.volume_residual_ml, 0);
    });
    if (calls != history.samples.size() || summary.sample_count != calls)
        throw std::runtime_error("Wrong streaming sample count");
    same_state(summary.initial, history.initial);
    same_state(summary.last.state, history.samples.back().state);
    close(summary.volume_initial_ml, history.volume_initial_ml, 0);
    close(summary.volume_max_residual_ml, history.volume_max_residual_ml, 0);

    // A failed observer must stop immediately, even for a very long protocol.
    struct Stop {};
    calls = 0;
    try {
        stream_transient(cfg, {{100000, 100000000, {}}}, [&](const TransientSample&) {
            if (++calls == 3) throw Stop{};
        });
        throw std::runtime_error("Ignored observer failure");
    } catch (const Stop&) {}
    calls = 0;
    try {
        stream_transient(cfg, {{1, 2, {}}, {1, 2, {{"missing", 0}}}},
                         [&](const TransientSample&) { ++calls; });
        throw std::runtime_error("Ignored invalid later segment");
    } catch (const std::invalid_argument&) {}
    if (calls) throw std::runtime_error("Invalid protocol notified observer");
    try {
        stream_transient(cfg, segments, {});
        throw std::runtime_error("Accepted missing observer");
    } catch (const std::invalid_argument&) {}
}
void mixed_boundaries(bool rk4) {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    cfg.max_cycles = 3;
    cfg.steps_per_cycle = 16;
    cfg.nodes = {{"source", Activation::junction}, {"store", Activation::passive, .5, 0, 8},
                 {"up", Activation::pressure}, {"down", Activation::pressure}};
    cfg.nodes[0].qsource = 1;
    cfg.nodes[2].pext = 7;
    cfg.branches = {{"injection", "source", "store", 1}, {"in", "up", "store", 2},
                    {"out", "store", "down", 3}, {"bypass", "up", "down", .01}};
    // Reservoir-to-reservoir bypass must not be counted. Powers of two give
    // exactly the same steps on the absolute and periodic time grids.
    const auto periodic = simulate(cfg);
    const auto history = simulate_transient(cfg, {{3, 48, {}}});
    close(periodic.cycles, 3, 0);
    close(periodic.boundary_net_ml, history.samples.back().external_net_ml, 1e-12);
    close(periodic.volume_max_drift, 0, 1e-8);
    for (std::size_t i = 0; i < periodic.beat.size(); ++i)
        close(periodic.beat[i].v[1], history.samples[32+i].state.v[1], 1e-12);

    // First overrides apply before initialization and persist across segments.
    // Compare the reused network with fresh single-step solves at every phase.
    const std::vector<TransientSegment> segments{{.25, 4, {{"up", 9}, {"source", -1}}},
                                                {.25, 4, {}}, {.5, 8, {{"down", 2}}}};
    auto run = simulate_transient(cfg, segments);
    streaming(cfg, segments, run);
    close(cfg.nodes[2].pext, 7, 0);
    close(run.initial.p[2], 9, 1e-12);
    cfg.nodes[2].pext = 9;
    cfg.nodes[0].qsource = -1;
    auto prev = Network(cfg).initial();
    for (std::size_t i = 0; i < run.samples.size(); ++i) {
        if (i == 8) cfg.nodes[3].pext = 2;
        const auto& sample = run.samples[i];
        prev = Network(cfg).step(sample.time_s, 1./16, prev);
        close(sample.state.p[1], prev.p[1], 1e-12);
        close(sample.state.q[0], -1, 1e-9);
        close(sample.external_net_ml, prev.v[1]-8, 1e-8);
    }
    close(run.volume_max_residual_ml, 0, 1e-8);
    for (const auto& seg : std::vector<TransientSegment>{
             {1, 1, {{"source", 1}, {"source", 2}}}, {1, 1, {{"unknown", 2}}},
             {1, 1, {{"up", std::numeric_limits<double>::infinity()}}},
             {1, std::numeric_limits<std::size_t>::max(), {}}}) {
        try { (void)simulate_transient(cfg, {seg}); }
        catch (const std::invalid_argument&) { continue; }
        throw std::runtime_error("Invalid transient protocol was accepted");
    }
}
void interval_averages(bool rk4) {
    Config c;
    c.hr=60; c.rk4=rk4;
    c.nodes={{"source",Activation::junction},{"sink",Activation::passive,1,0,10}};
    c.branches={{"in","source","sink",2}};
    c.boundaries={{"source",BoundaryKind::flow,{{0,0},{.25,4},{.5,0},{.75,-4},{1,0}}}};
    c.time_course=TimeCourse{2.25,18,8};
    const auto summary=stream_time_course(c,[](const auto& x) {
        close(x.state.qmean[0],0,1e-10);
        close(x.state.qforward[0],1,1e-10);
        close(x.state.q[0],0,1e-10);
        close(x.state.v[1],10,1e-10);
    });
    close(summary.output_samples,2,0);
    close(summary.last_sample_s,2,0);
    close(summary.integration.sample_count,18,0);
    close(summary.integration.last.time_s,2.25,0);
    close(summary.integration.last.external_net_ml,rk4?.5:.75,1e-10);
    try { (void)simulate(c); } catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("Fixed duration silently treated as periodic");
}
int main() {
    interval_averages(false);
    interval_averages(true);
    mixed_boundaries(false);
    mixed_boundaries(true);
    // Reservoir -> R -> C; exact two-stage analytic pressure response.
    Config c;
    Node p, v;
    p.name="reservoir"; p.activation=Activation::pressure; p.pext=10;
    v.name="storage"; v.ep=0.5; v.vinit=0;
    c.nodes={p,v};
    Branch b; b.name="R"; b.from=p.name; b.to=v.name; b.r=2;
    c.branches={b};
    for (bool rk : {false,true}) {
        c.rk4=rk;
        auto x=simulate_transient(c, {{1,1000,{}},{2,2000,{{"reservoir",2}}}});
        close(x.samples[999].time_s,1,1e-15);
        close(x.samples.back().time_s,3,1e-15);
        const double p1=10*(1-std::exp(-.25));
        const double p2=2+(p1-2)*std::exp(-.5);
        close(x.samples[999].state.p[1],p1,rk?1e-11:0.001);
        close(x.samples.back().state.p[1],p2,rk?1e-11:0.001);
        close(x.samples.back().external_net_ml,2*p2,rk?1e-10:0.002);
        close(x.volume_max_residual_ml,0,1e-8);
    }
    // Direct signed infusion and removal via a zero-storage junction (BE).
    c.rk4=false;
    c.nodes[0].activation=Activation::junction; c.nodes[0].pext=0;
    c.nodes[0].qsource=3;
    auto x=simulate_transient(c,{{.5,10,{}},{.25,5,{{"reservoir",-2}}},{.5,10,{{"reservoir",0}}}});
    close(x.samples[9].state.v[1],1.5,1e-9);
    close(x.samples.back().state.v[1],1,1e-9);
    close(x.samples.back().external_net_ml,1,1e-9);
    close(x.volume_max_residual_ml,0,1e-8);
    bool rejected=false;
    try { (void)simulate_transient(c,{{1,5,{{"storage",2}}}}); }
    catch(const std::invalid_argument&) { rejected=true; }
    if(!rejected) throw std::runtime_error("Accepted a non-boundary intervention");
    std::cout << "Absolute-time transient RC response, infusion/removal and mass ledger passed\n";
}
