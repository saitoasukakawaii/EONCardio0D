// Run from the repository root. Compile this same file against both archives.
#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/transient.hpp>

#include <algorithm>
#include <array>
#include <chrono>
#include <iostream>
#include <stdexcept>

using namespace eon::cardio;

template<class Run>
void measure(const char* name, Run run) {
    using Clock = std::chrono::steady_clock;
    run();  // warm up
    std::array<double, 7> ms{};
    for (auto& elapsed : ms) {
        const auto start = Clock::now();
        run();
        elapsed = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
    }
    std::sort(ms.begin(), ms.end());
    std::cout << name << ',' << ms.front() << ',' << ms[ms.size()/2] << ',' << ms.back() << '\n';
}

int main() {
    std::cout << "case,min_ms,median_ms,max_ms\n";
    for (const char* name : {"mixed", "ks_full", "mynard"}) {
        auto cfg = load_config(std::filesystem::path("examples") / (std::string(name) + ".yaml"));
        cfg.min_cycles = cfg.max_cycles = 10;
        measure(name, [&] {
            const auto r = simulate(cfg);
            if (r.cycles != 10 || r.volume_max_drift > 1e-7)
                throw std::runtime_error("Incorrect cycle count or volume balance");
        });
    }
    Config cfg;
    cfg.nodes = {{"in", Activation::junction}, {"tank", Activation::passive, 1, 0, 5}};
    cfg.branches = {{"R", "in", "tank", 1}};
    std::vector<TransientSegment> segments;
    for (int i = 0; i < 10000; ++i)
        segments.push_back({.001, 1, {{"in", i%2 ? -1. : 1.}}});
    measure("junction_10000", [&] {
        const auto r = simulate_transient(cfg, segments);
        if (r.samples.size() != segments.size() || r.volume_max_residual_ml > 1e-7)
            throw std::runtime_error("Incorrect transient sample count or volume balance");
    });
}
