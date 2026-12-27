#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/transient.hpp>
#include <iostream>

using namespace eon::cardio;
void require(bool ok, const char* label) {
    if (!ok) throw std::runtime_error(label);
}
template<class F> void rejects(F f) {
    try { f(); } catch (const std::exception&) { return; }
    throw std::runtime_error("invalid cuff setting accepted");
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) try {
#else
int main(int argc, char** argv) try {
#endif
    require(argc == 2,"examples directory required");
    const std::filesystem::path examples = argv[1];
    auto cfg = load_config(examples/"cuff_arm.yaml");
    const auto& p = *cfg.cuff_protocol;
    require(p.command(0)==0 && p.command(1)==0 && p.command(2)==75 &&
            p.command(3)==150 && p.command(4)==150 && p.command(6)==50 &&
            p.command(7)==0 && p.command(9)==0,"absolute pressure schedule");
    require(std::abs((p.pressure(3,1)+760)*179-910*180)<1e-9,"Boyle balance");
    rejects([&]{p.pressure(3,180);});
    rejects([&]{simulate(cfg);});
    auto invalid = cfg;
    invalid.rk4 = false;
    rejects([&]{Network net(invalid);});
    invalid = cfg;
    invalid.nodes[1].cuff_wall->transmission = 1.1;
    rejects([&]{Network net(invalid);});

    const auto& wall = *cfg.nodes[1].cuff_wall;
    for (double x : {-70.,-10.,0.,20.,100.}) {
        const double r = x<0 ? std::exp(.04*x) : 3.-2.*std::exp(-.02*x);
        require(std::abs(wall.pressure(r)-x)<1e-10,"inverse tube law");
        require(std::abs(wall.ratio(x)-r)<1e-13,"forward tube law");
    }

    const auto run = simulate_transient(cfg,{{4,16000,{}},{4,16000,{}}});
    require(run.volume_max_residual_ml < 1e-9,"blood inventory");
    const auto& peak = run.samples[15999].state;
    require(peak.v[1] > 0 && peak.v[1] < .1*run.initial.v[1],"collapse");
    require(peak.q[1] > 0 && peak.q[1] < .02 && std::abs(run.samples.back().state.q[1]-2)<1e-8,
            "flow suppression and recovery");
    auto control = cfg;
    control.nodes[1].cuff_wall->transmission = 0;
    auto off = simulate_transient(control,{{4,16000,{}}});
    require(std::abs(off.samples.back().state.q[1]-2)<1e-10,"uncoupled control");

    // Deliberately narrow synthetic command, entirely before the first
    // midpoint stage. Compare against stepping to all four absolute knots.
    auto pulse = cfg;
    pulse.cuff_protocol = eon::cuff::Protocol{2e-5,1e-5,1e-5,1e-5,50,0};
    for (bool driven : {false,true}) {
        if (driven) pulse.boundaries.push_back({"upstream",BoundaryKind::pressure,
            {{0,100},{2.5e-5,101},{4e-5,100},{1,100}}});
        const auto coarse = simulate_transient(pulse,{{2e-4,1,{}}});
        const auto split = simulate_transient(pulse,{{2e-5,1,{}},{1e-5,driven?2u:1u,{}},
                                                     {1e-5,1,{}},{1e-5,1,{}},{1.5e-4,1,{}}});
        const double v_end=coarse.samples.back().state.v[1];
        require(v_end < coarse.initial.v[1]-1e-4,"cuff command between output samples missed");
        require(std::abs(v_end-split.samples.back().state.v[1])<1e-10,"cuff knot stepping");
        require(coarse.volume_max_residual_ml<1e-12,"cuff substep balance");
    }

    const auto wrist = load_config(examples/"cuff_wrist.yaml");
    auto v = Network(wrist).initial().v;
    v[2] += .1;
    v[3] -= .05;
    require(std::abs(cuff_displacement(wrist,v)-.0575)<1e-12,"weighted double branch");
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
