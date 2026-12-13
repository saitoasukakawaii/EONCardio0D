// Mynard et al. (2012), Fig. 4. Gradient in, effective area out.
// Library integration only. The independent analytic reference is used for scoring.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>

using namespace eon::cardio;

int main() {
    auto cfg = parse_yaml(R"(hr: 75
integrator: rk4
modules:
  - {type: Pressure, name: Up, P: 3}
  - {type: Pressure, name: Down, P: 0}
  - {type: MynardValve, name: AV, from: Up, to: Down, Amax: 6.8, Amin: 0, length: 1, Kvo: 0.012, Kvc: 0.012, rho: 1.06, zeta0: 0}
)");
    std::cout << "case,pixel,time_s,dp_mmHg,fig4_cm2,eon_cm2,analytic_cm2\n"
              << std::setprecision(12);
    auto& valve = cfg.branches.at(0).dynamic_valve.value();
    State state;
    std::string group, line;
    double previous = 0, analytic = 0;
    int start = 0, last = 0;
    if (!std::getline(std::cin, line) || line.substr(0, line.find('\r')) != "case,pixel,dp_mmHg,area_cm2")
        throw std::runtime_error("Expected Mynard Fig. 4 input header");
    while (std::getline(std::cin, line)) {
        std::replace(line.begin(), line.end(), ',', ' ');
        std::istringstream input(line);
        std::string name;
        int x;
        double dp, reference;
        std::string extra;
        if (!(input >> name >> x >> dp >> reference) || (input >> extra) ||
            !std::isfinite(dp) || !std::isfinite(reference) || x < 0 || x > 1936 ||
            (name != "normal" && name != "mild" && name != "severe"))
            throw std::runtime_error("Invalid Fig. 4 input");
        if (name != group) {
            group = name;
            // Tables II & III. No calibration to measured areas.
            valve.kvo = valve.kvc = name == "normal" ? .012 : name == "mild" ? .001 : .0002;
            valve.amax = 6.8 * (name == "normal" ? 1. : name == "mild" ? .5 : .15);
            start = x;
            state = Network(cfg).initial();
            analytic = 0;
        } else {
            if (x != last+2) throw std::runtime_error("Missing sample");
            constexpr int n = 64;
            constexpr double h = (2*.2/148.)/n; // Fig. 4 scale bar = 148 pixels
            for (int i = 0; i < n; ++i) {
                // Piecewise-constant midpoint pressure over each RK4 substep.
                const double p = previous + (dp-previous)*((i+.5)/n);
                cfg.nodes.at(0).pext = p;
                state = Network(cfg).step((last-start)*.2/148. + (i+1)*h, h, state);
                // Exact evolution of Eqs. 6-7 over the same constant forcing.
                const double target = p >= 0 ? 1. : 0.;
                analytic = target + (analytic-target)*std::exp(-std::abs(p)*1333.22*valve.kvo*h);
            }
        }
        std::cout << name << ',' << x << ',' << (x-start)*.2/148. << ',' << dp << ','
                  << reference << ',' << valve.amax*state.motion.at(0) << ','
                  << valve.amax*analytic << '\n';
        last = x;
        previous = dp;
    }
    if (group.empty() || std::cin.bad() || !std::cout)
        throw std::runtime_error("Missing data or I/O failure in Fig. 4 replay");
}
