// Transfer the multi-beat protocol of van Osta et al. (2025)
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
constexpr double p_target = 90.0, q_target = 5.0 * 1000 / 60;
using Flow = std::array<double, 6>;
struct LV { double v, p; };
struct Beat {
    Flow mean{};
    std::vector<LV> trace;
    double drift = 0;
    double map = 0, la = 0, effective_volume = 0, resistance = 0;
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

Run solve(Config cfg, double ms, bool pfc = false) {
    const double period = 60 / cfg.hr;
    const int n = static_cast<int>(std::lround(1000 * period / ms));
    const double dt = period / n;
    if (std::abs(dt * 1000 - ms) > 1e-10 || cfg.rk4)
        throw std::runtime_error("Expected nested implicit Euler grids");
    cfg.steps_per_cycle = n;
    const auto sa = index(cfg.nodes, "SA"), sv = index(cfg.nodes, "SV");
    const auto la = index(cfg.nodes, "LA");
    const auto bed = pfc ? index(cfg.branches, "bed") : 0;
    if (pfc && (cfg.branches[bed].from != "SA" || cfg.branches[bed].to != "SV"))
        throw std::runtime_error("Feedback requires the mixed_r peripheral resistor");
    const auto lv = index(cfg.nodes, "LV");
    const std::array<std::size_t, 6> ports{
        index(cfg.branches, "return"), index(cfg.branches, "TV"),
        index(cfg.branches, "PValve"), index(cfg.branches, "pulmonary_return"),
        index(cfg.branches, "MV"), index(cfg.branches, "AV")};
    auto state = Network(cfg).initial();
    auto volume = [&] { return std::accumulate(state.v.begin(), state.v.end(), 0.0); };
    const double initial = volume();
    Run run(pfc ? 250 : 100);
    double sp = 1, exchange = 0;
    for (auto& beat : run) {
        const Network net(cfg);
        beat.trace.reserve(n);
        beat.effective_volume = volume();
        if (pfc) beat.resistance = cfg.branches[bed].r;
        for (int i = 1; i <= n; ++i) {
            state = net.step(i * dt, dt, state);
            beat.trace.push_back({state.v[lv], state.p[lv]});
            if (pfc) {
                // Eq. (2.3) via splitting. The native step already transferred
                // q*dt. Correct SA and SV to fluxes sp*q and q/sp, respectively.
                const double dv = dt * state.q[bed];
                state.v[sa] -= dv * (sp - 1);
                state.v[sv] += dv * (1/sp - 1);
                exchange += dv * (1/sp - sp);
                for (auto k : {sa, sv}) {
                    const auto& u = cfg.nodes[k];
                    state.p[k] = u.pext + u.ep * (state.v[k] - u.v0);
                }
            }
            beat.map += state.p[sa] / n;
            beat.la += state.p[la] / n;
            const double drift = std::abs(volume() - initial - exchange);
            if (!(drift < 1e-5) || !std::isfinite(state.p[lv]))
                throw std::runtime_error("Nonfinite result or volume drift >= 1e-5 mL");
            beat.drift = std::max(beat.drift, drift);
            for (std::size_t j = 0; j < ports.size(); ++j)
                beat.mean[j] += state.q[ports[j]] / n;
        }
        if (pfc) {
            // Eqs. (2.2), (2.4). Last beat senses drive the next one, f=1.
            sp = beat.map / p_target;
            const double sq = beat.mean[0] / q_target;
            if (!(sp > 0 && sq > 0 && beat.la <= 50))
                throw std::runtime_error("PFC outside test domain");
            cfg.branches[bed].r *= sq / sp;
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

// One-based first beat after which BOTH waveform targets stay met.
// Empty if even the last beat misses a target.
std::string first_accurate(const Run& run, const Beat& reference) {
    for (auto i = run.size(); i > 0; --i) {
        const auto e = mae(run[i-1], reference);
        if (e.v > 0.1 || e.p > 0.1)
            return i == run.size() ? "" : std::to_string(i+1);
    }
    return "1";
}

void report(const std::string& model, double dt, const Run& run, const Beat& fine) {
    const int cycles = static_cast<int>(run.size());
    std::vector<double> score(cycles);
    double drift = 0;
    const auto settled = first_accurate(run, run.back());
    const auto accurate = first_accurate(run, fine);
    for (int i = 0; i < cycles; ++i) {
        if (i) score[i] = residual(run[i].mean, run[i-1].mean);
        drift = std::max(drift, run[i].drift);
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
        std::cout << accurate;
        std::cout << ',' << drift << ',' << score.back() << '\n';
    }
}
void controlled(double ms, const Run& run, const Beat& fine) {
    const auto& last = run.back();
    const auto accurate = first_accurate(run, fine);
    double drift = 0;
    for (const auto& beat : run) drift = std::max(drift, beat.drift);
    // Eq. (2.5) and the authors' plotting convention scale only the
    // six-port term differently. Keep both so the distinction is visible.
    for (double scale : {1., 1000.}) {
        auto score = [&](std::size_t i) {
            return std::hypot(run[i].mean[0] / q_target - 1,
                              scale * residual(run[i].mean, run[i-1].mean));
        };
        for (double threshold : {1e-2, 1e-3, 1e-4}) {
            std::size_t i = 1;
            while (i < run.size() && score(i) >= threshold) ++i;
            if (i == run.size() || !(score(run.size()-1) < threshold))
                throw std::runtime_error("PFC missed threshold");
            const auto error = mae(run[i], fine);
            const auto floor = mae(last, fine);
            std::cout << ms << ',' << scale << ',' << threshold << ',' << i+1
                      << ',' << score(i) << ',' << error.v << ',' << error.p
                      << ',' << floor.v << ',' << floor.p << ',' << last.map
                      << ',' << last.mean[0] * 0.06 << ',' << last.effective_volume
                      << ',' << last.resistance << ',' << drift
                      << ',' << score(run.size()-1) << ',' << accurate << '\n';
        }
    }
}
} // namespace

int main(int argc, char** argv) try {
    const bool pfc = argc == 3 && std::string(argv[2]) == "--pfc";
    if (argc != 2 && !pfc)
        throw std::invalid_argument("Usage: van_osta_steady examples [--pfc]");
    const Flow q{2,2,2,2,2,2}, old{1,1,1,1,1,1};
    if (residual(q, old) != 0.5 || residual(q, q) != 0)
        throw std::logic_error("Flow normalization failed");
    std::cout << std::setprecision(10);
    if (pfc) {
        std::cout << "dt_ms,flow_scale,threshold,first_beat,score,total_V_mL,total_p_mmHg,"
                     "final_V_mL,final_p_mmHg,final_MAP_mmHg,final_VR_L_min,final_volume_mL,"
                     "final_R_mmHg_s_mL,budget_drift_mL,score_final,total_start\n";
        const auto cfg = load_config(std::filesystem::path(argv[1]) / "mixed_r.yaml");
        const auto fine = solve(cfg, 0.1, true);
        controlled(0.1, fine, fine.back());
        for (double ms : {0.5, 1.0, 2.0, 5.0})
            controlled(ms, solve(cfg, ms, true), fine.back());
        return 0;
    }
    std::cout << "model,dt_ms,threshold_eq21,threshold_x1000,first_beat,eq21,"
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
