// Compose the mixed example directly in C++ without a configuration file.
// Ports are ordinary node names. Connect the modules before constructing Network.
#include <eoncardio0d/cardio.hpp>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using namespace eon::cardio;

void add_heart_half(Config& cfg, Node atrium, Node ventricle,
                    const std::string& inlet_valve, const std::string& outlet_valve,
                    const std::string& artery) {
    cfg.nodes.push_back(atrium);
    cfg.nodes.push_back(ventricle);
    cfg.branches.push_back({inlet_valve, atrium.name, ventricle.name, 0.006, 0, 0, 0, true});
    cfg.branches.push_back({outlet_valve, ventricle.name, artery, 0.010, 0, 0, 0, true});
}

Node compliance(std::string name, double c, double initial_volume) {
    return {name, Activation::passive, 1/c, 0, initial_volume};
}

void add_systemic(Config& cfg, const std::string& inlet, const std::string& outlet) {
    cfg.nodes.push_back(compliance(inlet, 1.2, 90));
    cfg.nodes.push_back(compliance("SA", 0.5, 36));
    cfg.nodes.push_back(compliance("SV", 100, 690));
    cfg.branches.push_back({"aorta", inlet, "SA", 0.04, 0.001});
    cfg.branches.push_back({"return", "SV", outlet, 0.02});
}

void add_bed(Config& cfg, const std::string& inlet, const std::string& outlet) {
    cfg.nodes.push_back(compliance("bed", 0.35, 21));
    cfg.branches.push_back({"bed.in", inlet, "bed", 0.18});
    cfg.branches.push_back({"bed.out", "bed", outlet, 0.70});
}

void add_pulmonary(Config& cfg, const std::string& inlet, const std::string& outlet) {
    cfg.nodes.push_back(compliance(inlet, 3, 33));
    cfg.nodes.push_back(compliance("PV", 20, 170));
    cfg.branches.push_back({"lung", inlet, "PV", 0.08});
    cfg.branches.push_back({"pulmonary_return", "PV", outlet, 0.015});
}

Config compose() {
    Config cfg;
    cfg.hr = 75;
    add_heart_half(cfg, {"LA", Activation::atrium, 0.25, 0.25, 16},
                   {"LV", Activation::ventricle, 0.056, 2.87, 125}, "MV", "AV", "AO");
    add_systemic(cfg, "AO", "RA");
    add_bed(cfg, "SA", "SV");
    add_heart_half(cfg, {"RA", Activation::atrium, 0.13, 0.13, 25},
                   {"RV", Activation::ventricle, 0.05, 0.48, 130}, "TV", "PValve", "PA");
    add_pulmonary(cfg, "PA", "LA");
    return cfg;
}

void run(const Config& cfg, const std::string& label, double reference_co) {
    const auto result = simulate(cfg);
    const auto valve = std::find_if(cfg.branches.begin(), cfg.branches.end(),
                                    [](const Branch& b) { return b.name == "AV"; });
    if (valve == cfg.branches.end()) throw std::logic_error("Missing AV");
    const auto j = static_cast<std::size_t>(valve - cfg.branches.begin());
    double stroke_volume = 0;
    for (const auto& state : result.beat) stroke_volume += result.dt * state.q.at(j);
    const double co = stroke_volume * cfg.hr / 1000;
    std::cout << label << "  CO = " << co << " L/min, " << result.cycles << " beats\n";
    if (!result.converged || !(std::abs(co-reference_co) < 1e-7))
        throw std::runtime_error(label + " differs from the JSON model reference");
}
} // namespace

int main() {
    try {
        auto cfg = compose();
        run(cfg, "RCR", 5.348679185393829);
        eon::cardio::replace_rcr_with_r(cfg, "bed", "SV");
        run(cfg, "R", 5.443060787990189);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
