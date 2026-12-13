// Varanis et al. 2026, Eqs. (5)-(10). EON advances all nodes and branches.
// Only the tangent and inverse of the nonlinear storage law are external.
#include <eoncardio0d/cardio.hpp>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
using namespace eon::cardio;

struct Case { const char* name; double a, b, reflux; };

void run(Config cfg, const Case& c, const std::filesystem::path& out, bool original_r6) {
    const std::string name=(original_r6?"source_":"")+std::string(c.name);
    // Secondary diagnostic only: Avanzolini (1988), Table III, PAR R6.
    if (original_r6) cfg.branches.at(5).r=.03376;
    if (cfg.nodes.at(0).name!="AO" || cfg.branches.at(0).name!="AV")
        throw std::invalid_argument("Unexpected fixture layout");
    if (c.reflux>0) {
        cfg.branches[0].r = .08 + .4*.003751;
        Branch leak;
        leak.valve = true;
        leak.name = "reflux";
        leak.from = "AO";
        leak.to = "LV";
        leak.r = cfg.branches[0].r/c.reflux;
        cfg.branches.push_back(leak);
    }
    const bool nonlinear = c.b>0;
    if (nonlinear) {
        auto& a = cfg.nodes[0];
        a.vinit = -c.a*std::expm1(-c.b*71.112)/c.b;
        a.ep = 1/(c.a-c.b*a.vinit);
        a.pext = 71.112-a.ep*a.vinit;
    }
    Network net(cfg);
    State y=net.initial();
    auto volume = [&](){return std::accumulate(y.v.begin(),y.v.end(),0.0);};
    const double initial = volume();
    double drift=0;
    std::ofstream f(out/(name+".csv"));
    f.exceptions(std::ios::failbit|std::ios::badbit);
    f << std::setprecision(15)
      << "t,Pao,Qsa,Psys,Qsv,Pra,Vrv,Ppa,Qpa,Ppul,Qpv,Pla,Vlv\n";
    auto write = [&](double t) {
        f << t;
        for (double x : {y.p[0],y.q[1],y.p[1],y.q[2],y.p[2],y.v[3]-24/.328,
                         y.p[4],y.q[5],y.p[5],y.q[6],y.p[6],y.v[7]-50/1.375})
            f << ',' << x;
        f << '\n';
    };
    write(0.);
    constexpr int stride=4, n=29999*stride;
    constexpr double dt=30./n;
    for (int i=1;i<=n;++i) {
        if (nonlinear) {
            // V(P) = A/b (1-exp(-bP)). dV/dP = A-bV. Rebuild the local
            // pressure tangent at the old endpoint, never reset integral states.
            auto& a=cfg.nodes[0];
            if (!(c.a-c.b*y.v[0]>0)) throw std::runtime_error("AO overfilled");
            a.ep=1/(c.a-c.b*y.v[0]);
            a.pext=y.p[0]-a.ep*y.v[0];
            y=Network(cfg).step(i*dt,dt,y);
            y.p[0]=-std::log1p(-c.b*y.v[0]/c.a)/c.b;
            if (!std::isfinite(y.p[0])) throw std::runtime_error("Invalid AO");
        } else y=net.step(i*dt,dt,y);
        drift=std::max(drift,std::abs(volume()-initial));
        if (i%stride==0) write(i*dt);
    }
    std::cout << name << " drift_mL " << drift << '\n';
    if (drift>1e-7) throw std::runtime_error("Volume drift");
}

int main(int argc,char** argv) {
    if (argc!=3) return 1;
    auto cfg=load_config(argv[1]);
    std::filesystem::create_directories(argv[2]);
    for (const auto& c : std::array<Case,6>{{
            {"linear",0,0,0},{"nominal",1.47,.023,0},{"compliant",1.47,.01,0},
            {"stiff",1.47,.04,0},{"reflux",1.47,.023,.05},
            {"arteriosclerosis",1.47*.68,.023*1.75,0}}}) {
        run(cfg,c,argv[2],false);
        run(cfg,c,argv[2],true);
    }
}
