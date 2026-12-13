// Use the production network and take samples on the authors' fifth beat.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using namespace eon::cardio;

int main(int argc, char** argv) {
    if (argc != 2) throw std::invalid_argument("Supply case directory");
    std::cout << "case,substeps,sample,time,plv,psa,psv,pao,vlv,qav,qmv,qsys\n"
              << std::setprecision(15);
    for (std::string name : {"closed", "open", "control", "eq15"}) {
        const Config cfg = load_config(std::filesystem::path(argv[1]) / (name+".yaml"));
        Network net(cfg);
        const double period = 60/cfg.hr;
        for (int substeps : {64, 128}) {
            const int points = 99*substeps;
            const double h = period/points;
            State y = net.initial();
            double drift = 0;
            for (int i = 1; i <= 5*points; ++i) {
                y = net.step(i*h, h, y);
                if (name == "closed")
                    drift = std::max(drift, std::abs(y.v[0]+y.v[1]+y.v[2]-280));
                if (i < 4*points || i%substeps) continue;
                const double pao = std::max(y.p[0], y.p[1]);
                // Eq. 15 uses an equivalent RC pair. Recover physical systemic flow.
                const double qsys = name == "eq15" ? (pao-y.p[2])/1.11 : y.q[2];
                std::cout << name << ',' << substeps << ',' << i/substeps-396 << ','
                          << i*h << ',' << y.p[0] << ',' << y.p[1] << ',' << y.p[2] << ','
                          << pao << ',' << y.v[0] << ',' << y.q[0] << ',' << y.q[1] << ','
                          << qsys << '\n';
            }
            if (name == "closed") {
                std::cerr << "DRIFT " << substeps << " " << drift << " mL\n";
                if (drift > 1e-8) throw std::runtime_error("Volume drift");
            }
        }
    }
}
