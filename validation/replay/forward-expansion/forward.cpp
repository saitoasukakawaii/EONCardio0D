// Use the production network and take samples on the authors' fifth beat.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using namespace eon::cardio;

// Eq. 11 adds dVsv/dt = max(Plv-Psa, 0)/Rsys to the usual runoff,
// with equal and opposite dVsa/dt. For this split subproblem LV is
// frozen and the pressure gap grows exponentially during ejection.
// A symmetric composition preserves total volume and avoids divisions
// by pressure gradients. Network::step refreshes pressures from volume.
State printed_step(const Network& net, const State& y, double t, double h) {
    auto mid = net.step(t-.5*h, .5*h, y);
    const double gap = std::max(0., mid.p[0]-mid.p[1]);
    const auto& cfg = net.config();
    const double cao = 1./cfg.nodes[1].ep;
    const double rsys = cfg.branches[2].r;
    const double transfer = cao*gap*std::expm1(h/(rsys*cao));
    mid.v[1] -= transfer;
    mid.v[2] += transfer;
    return net.step(t, .5*h, mid);
}

int main(int argc, char** argv) {
    if (argc != 2) throw std::invalid_argument("Supply case directory");
    std::cout << "case,substeps,sample,time,plv,psa,psv,pao,vlv,qav,qmv,qsys\n"
              << std::setprecision(15);
    for (std::string name : {"closed", "open", "control", "eq15", "closed_control", "eq11"}) {
        const Config cfg = load_config(std::filesystem::path(argv[1]) / (name+".yaml"));
        Network net(cfg);
        const bool closed = cfg.nodes[2].activation != Activation::pressure;
        const double period = 60/cfg.hr;
        for (int substeps : {64, 128}) {
            const int points = 99*substeps;
            const double h = period/points;
            State y = net.initial();
            double drift = 0;
            for (int i = 1; i <= 5*points; ++i) {
                y = name == "eq11" ? printed_step(net, y, i*h, h) : net.step(i*h, h, y);
                if (closed)
                    drift = std::max(drift, std::abs(y.v[0]+y.v[1]+y.v[2]-280));
                if (i < 4*points || i%substeps) continue;
                const double pao = std::max(y.p[0], y.p[1]);
                // Eq. 15 uses an equivalent RC pair. Recover physical systemic flow.
                const double qsys = name == "eq15" ? (pao-y.p[2])/1.11 :
                                    name == "eq11" ? (pao-y.p[2])/cfg.branches[2].r : y.q[2];
                std::cout << name << ',' << substeps << ',' << i/substeps-396 << ','
                          << i*h << ',' << y.p[0] << ',' << y.p[1] << ',' << y.p[2] << ','
                          << pao << ',' << y.v[0] << ',' << y.q[0] << ',' << y.q[1] << ','
                          << qsys << '\n';
            }
            if (closed) {
                std::cerr << "DRIFT " << name << " " << substeps << " " << drift << " mL\n";
                if (drift > 1e-8) throw std::runtime_error("Volume drift");
            }
        }
    }
}
