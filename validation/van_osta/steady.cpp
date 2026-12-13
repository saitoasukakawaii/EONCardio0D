// Transfer the unregulated multi-beat protocol of van Osta et al. (2025)
// to the EON examples. The solver, valves and chamber mechanics differ.
#include <eoncardio0d/cardio.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

namespace {
using namespace eon::cardio;
constexpr int cycles = 100;
using Flow = std::array<double, 6>;
struct LV { double v, p; };
struct Beat {
    Flow mean{};
    std::vector<LV> trace;
    double drift = 0;
};
using Run = std::vector<Beat>;

template<class T>
std::size_t index(const std::vector<T>& items, const std::string& name) {
    for (std::size_t i = 0; i < items.size(); ++i)
        if (items[i].name == name) return i;
    throw std::runtime_error("Missing " + name);
}

// Eq. (2.1), before the 1e3 plotting factor in stability_multi-beat.py.
double residual(const Flow& q, const Flow& old) {
    const double mean = std::accumulate(q.begin(), q.end(), 0.0) / q.size();
    if (!(mean > 0)) throw std::runtime_error("Nonpositive mean flow");
    double sum = 0;
    for (std::size_t v = 0; v < q.size(); ++v)
        sum += (q[v] - old[v]) * (q[v] - old[v]);
    return std::sqrt(sum / q.size()) / mean;
}

Run solve(Config cfg, double ms) {
    const double period = 60 / cfg.hr;
    const int n = static_cast<int>(std::lround(1000 * period / ms));
    const double dt = period / n;
    if (std::abs(dt * 1000 - ms) > 1e-10 || cfg.rk4)
        throw std::runtime_error("Expected nested implicit Euler grids");
    cfg.steps_per_cycle = n;
    const Network net(cfg);
    const auto lv = index(cfg.nodes, "LV");
    const std::array<std::size_t, 6> ports{
        index(cfg.branches, "return"), index(cfg.branches, "TV"),
        index(cfg.branches, "PValve"), index(cfg.branches, "pulmonary_return"),
        index(cfg.branches, "MV"), index(cfg.branches, "AV")};
    auto state = net.initial();
    auto volume = [&] { return std::accumulate(state.v.begin(), state.v.end(), 0.0); };
    const double initial = volume();
    Run run(cycles);
    for (auto& beat : run) {
        beat.trace.reserve(n);
        for (int i = 1; i <= n; ++i) {
            state = net.step(i * dt, dt, state);
            beat.trace.push_back({state.v[lv], state.p[lv]});
            const double drift = std::abs(volume() - initial);
            if (!(drift < 1e-5) || !std::isfinite(state.p[lv]))
                throw std::runtime_error("Nonfinite result or volume drift >= 1e-5 mL");
            beat.drift = std::max(beat.drift, drift);
            for (std::size_t j = 0; j < ports.size(); ++j)
                beat.mean[j] += state.q[ports[j]] / n;
        }
    }
    return run;
}

LV mae(const Beat& test, const Beat& reference) {
    const auto n = test.trace.size();
    const auto stride = reference.trace.size() / n;
    if (!stride || stride * n != reference.trace.size())
        throw std::runtime_error("Non-nested reference grid");
    LV sum{};
    for (std::size_t i = 0; i < n; ++i) {
        // EON emits right endpoints dt, ..., T. Align the same phase exactly.
        const auto b = reference.trace[(i + 1) * stride - 1];
        sum.v += std::abs(test.trace[i].v - b.v);
        sum.p += std::abs(test.trace[i].p - b.p);
    }
    return {sum.v / n, sum.p / n};
}

void report(const std::string& model, double dt, const Run& run, const Beat& fine) {
    std::array<double, cycles> score{};
    double drift = 0;
    int settled = 0, accurate = 0;
    for (int i = 0; i < cycles; ++i) {
        if (i) score[i] = residual(run[i].mean, run[i-1].mean);
        drift = std::max(drift, run[i].drift);
        // Report the first beat from which BOTH waveform targets stay met.
        auto update = [i](LV error, int& start) {
            if (error.v <= 0.1 && error.p <= 0.1) {
                if (!start) start = i+1;
            } else start = 0;
        };
        update(mae(run[i], run.back()), settled);
        update(mae(run[i], fine), accurate);
    }
    const LV floor = mae(run.back(), fine);
    // 1e-1 on the unscaled Eq. (2.1) and 1e-1, 1e-3, 1e-4 on
    // the authors' scaled axis, plus intermediate decades.
    for (double threshold : {1e-1, 1e-2, 1e-3, 1e-4, 1e-5, 1e-6, 1e-7}) {
        auto found = std::find_if(score.begin()+1, score.end(),
                                  [threshold](double e) { return e < threshold; });
        if (found == score.end()) throw std::runtime_error("Threshold missed after 100 beats");
        const auto idx = found - score.begin();
        const auto same = mae(run[idx], run.back());
        const auto total = mae(run[idx], fine);
        std::cout << model << ',' << dt << ',' << threshold << ',' << threshold * 1000
                  << ',' << idx+1 << ',' << *found << ',' << same.v << ',' << same.p
                  << ',' << total.v << ',' << total.p << ',' << floor.v << ',' << floor.p
                  << ',' << settled << ',';
        if (accurate) std::cout << accurate;
        std::cout << ',' << drift << ',' << score.back() << '\n';
    }
}
} // namespace

int main(int argc, char** argv) try {
    if (argc != 2) throw std::invalid_argument("Usage: van_osta_steady examples");
    const Flow q{2,2,2,2,2,2}, old{1,1,1,1,1,1};
    if (residual(q, old) != 0.5 || residual(q, q) != 0)
        throw std::logic_error("Flow normalization failed");
    std::cout << std::setprecision(10)
              << "model,dt_ms,threshold_eq21,threshold_x1000,first_beat,eq21,"
                 "same_V_mL,same_p_mmHg,total_V_mL,total_p_mmHg,"
                 "final_V_mL,final_p_mmHg,same_start,total_start,drift_mL,eq21_final\n";
    for (const std::string model : {"mixed", "mixed_r"}) {
        const auto cfg = load_config(std::filesystem::path(argv[1]) / (model + ".yaml"));
        const auto fine = solve(cfg, 0.1);
        report(model, 0.1, fine, fine.back());
        for (double ms : {0.5, 1.0, 2.0, 5.0})
            report(model, ms, solve(cfg, ms), fine.back());
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
