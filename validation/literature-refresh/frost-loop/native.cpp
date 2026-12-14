#include <eoncardio0d/cardio.hpp>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
using namespace eon::cardio;

void reject(Config cfg) {
    try { Network invalid(cfg); }
    catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("unsupported mixed cosine configuration accepted");
}
int main(int argc, char** argv) {
    try {
        if (argc != 3) throw std::invalid_argument("usage: eon-frost-loop CONFIG N");
        const int n = std::stoi(argv[2]);
        if (n != 100000 && n != 200000) throw std::invalid_argument("unexpected step grid");
        const auto cfg = load_config(argv[1]);
        if (cfg.nodes.size()!=10 || cfg.branches.size()!=10) throw std::runtime_error("bad fixture topology");
        auto bad=cfg; bad.rk4=false; reject(bad);
        bad=cfg; bad.nodes[0].rise=0; reject(bad);
        bad=cfg; bad.nodes[0].passive_exponent=0; reject(bad);
        bad=cfg; bad.nodes[0].transition=0.1; reject(bad);
        const Network net(cfg);
        auto s=net.initial();
        std::cout << "t";
        for (const auto& u:cfg.nodes) std::cout << ",V_" << u.name;
        for (const auto& u:cfg.nodes) std::cout << ",P_" << u.name;
        for (const auto& b:cfg.branches) std::cout << ",Q_" << b.name;
        std::cout << "\n" << std::setprecision(17);
        const double h=1.0/n;
        double initial=0;
        for (double v:s.v) initial+=v;
        for (int i=0; i<=2*n; ++i) {
            double total=0;
            for (double v:s.v) total+=v;
            if (!std::isfinite(total)||std::abs(total-initial)>1e-7) throw std::runtime_error("closed-loop volume drift");
            if (i%(n/500)==0) {
                std::cout << i*h;
                for (double v:s.v) std::cout << ',' << v;
                for (double p:s.p) std::cout << ',' << p;
                for (double q:s.q) std::cout << ',' << q;
                std::cout << '\n';
            }
            if (i<2*n) s=net.step((i+1)*h,h,s);
        }
        return 0;
    } catch (const std::exception& ex) {
        std::cerr << ex.what() << '\n'; return 2;
    }
}
