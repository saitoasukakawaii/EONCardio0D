// Native transient experiment. The imposed junction flow is constant on each step.
#include <eoncardio0d/transient.hpp>
#include <iomanip>
#include <iostream>

using namespace eon::cardio;

int main() {
    double period, systole, peak, resistance, compliance, proximal, initial;
    int n, square;
    if (!(std::cin >> square >> period >> systole >> peak >> resistance >> compliance
          >> proximal >> initial >> n) || (square != 0 && square != 1) ||
        !(period > systole && systole > 0 && peak > 0 && resistance > 0 &&
          compliance > 0 && proximal > 0 && initial >= 0 && n >= 10 && n <= 100000))
        throw std::invalid_argument("Invalid pulsatile Windkessel input");
    const double h = period/n;
    if (std::abs(systole/h - std::round(systole/h)) > 1e-9)
        throw std::invalid_argument("Place end of ejection on a grid point");
    Config cfg;
    cfg.rk4 = true;
    cfg.hr = 60/period;
    cfg.steps_per_cycle = n;
    Node source, storage, sink;
    source.name = "inlet";
    source.activation = Activation::junction;
    storage.name = "artery";
    storage.ep = 1/compliance;
    storage.vinit = initial*compliance;
    sink.name = "outlet";
    sink.activation = Activation::pressure;
    cfg.nodes = {source, storage, sink};
    Branch a, b;
    a.name = "proximal"; a.from = "inlet"; a.to = "artery"; a.r = proximal;
    b.name = "distal"; b.from = "artery"; b.to = "outlet"; b.r = resistance;
    cfg.branches = {a, b};
    std::vector<TransientSegment> protocol;
    for (int i = 0; i < n; ++i) {
        const double t = (i+.5)*h;
        const double q = t >= systole ? 0 : square ? peak : peak*std::sin(std::acos(-1.)*t/systole);
        protocol.push_back({h, 1, {{"inlet", q}}});
    }
    const auto result = simulate_transient(cfg, protocol);
    std::cout << "time_s,q_in,q_out,p_rc,p_rcr,volume_ml,residual_ml\n" << std::setprecision(17);
    for (const auto& point : result.samples) {
        const auto& s = point.state;
        std::cout << point.time_s << ',' << s.q[0] << ',' << s.q[1] << ',' << s.p[1]
                  << ',' << s.p[0] << ',' << s.v[1] << ',' << point.volume_residual_ml << '\n';
    }
}
