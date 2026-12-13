// Mynard et al. (2012), Figs. 6 and 7. Native 0D EON valve driven by digitized pressure.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>

using namespace eon::cardio;

struct Spec {
    double kvo, kvc, annulus, mst, bar_pixels;
};

// Tables II and III, Section 2.4. The time bar spans 0.2 s.
const std::map<std::string, Spec> cases = {
    {"PV",    {.02, .02, 7.1, 1., 181.}},
    {"PV_PH", {.02, .02, 7.1, 1., 181.}},
    {"MV",    {.03, .04, 7.7, 1., 172.}},
    {"MV_MS", {.03, .04, 7.7, .3, 172.}}
};

State advance(Config& config, const State& old, double t, double step,
              double p0, double p1, int count) {
    State y = old;
    const double h = step / count;
    for (int i = 0; i < count; ++i) {
        // Each pressure update preserves the EON motion and flow states.
        config.nodes.at(0).pext = p0 + (p1-p0)*((i+.5)/count);
        y = Network(config).step(t+(i+1)*h, h, y);
    }
    return y;
}

int main() {
    auto cfg = parse_yaml(R"(hr: 75
integrator: rk4
modules:
  - {type: Pressure, name: Up, P: 0}
  - {type: Pressure, name: Down, P: 0}
  - {type: MynardValve, name: Valve, from: Up, to: Down, Amax: 7.1, Amin: 0, length: 1, Kvo: 0.02, Kvc: 0.02, rho: 1.06, zeta0: 0}
)");
    auto& valve = cfg.branches.at(0).dynamic_valve.value();
    State coarse, fine;
    std::string group, line;
    double previous = 0;
    int start = 0, last = 0;
    std::cout << "case,pixel,time_s,dp_mmHg,observed_cm2,eon64_cm2,eon128_cm2\n"
              << std::setprecision(12);
    std::getline(std::cin, line);
    while (std::getline(std::cin, line)) {
        std::replace(line.begin(), line.end(), ',', ' ');
        std::istringstream input(line);
        std::string name;
        int x;
        double dp, reference;
        if (!(input >> name >> x >> dp >> reference))
            throw std::runtime_error("Invalid Fig. 6 or 7 input");
        const auto& spec = cases.at(name);
        const double seconds_per_pixel = .2 / spec.bar_pixels;
        if (name != group) {
            group = name;
            valve.kvo = spec.kvo;
            valve.kvc = spec.kvc;
            valve.amax = spec.annulus * spec.mst;
            start = x;
            cfg.nodes.at(0).pext = dp;
            fine = coarse = Network(cfg).initial();
        } else {
            if (x != last+2) throw std::runtime_error("Missing sample");
            const double t = (last-start)*seconds_per_pixel;
            coarse = advance(cfg, coarse, t, 2*seconds_per_pixel, previous, dp, 64);
            fine = advance(cfg, fine, t, 2*seconds_per_pixel, previous, dp, 128);
        }
        std::cout << name << ',' << x << ',' << (x-start)*seconds_per_pixel << ',' << dp
                  << ',' << reference << ',' << valve.amax*coarse.motion.at(0)
                  << ',' << valve.amax*fine.motion.at(0) << '\n';
        last = x;
        previous = dp;
    }
}
