// Isolate the left AV plane. Prescribe the *measured* Fig. 10 sweep on
// the left only. The right side still uses the dynamical tissue model.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

using namespace eon::cardio;
int main(int argc, char** argv) {
    if (argc!=4) return 1;
    auto cfg=load_config(argv[1]);
    if (cfg.nodes.at(0).name!="LA" || cfg.nodes.at(1).name!="LV" ||
        cfg.diaphragms.at(0).name!="Left" || cfg.branches.at(0).name!="AV")
        throw std::runtime_error("Unexpected KS configuration");
    const double scale=cfg.diaphragms[0].area*1.e6;
    cfg.diaphragms.erase(cfg.diaphragms.begin());
    Network net(cfg);
    State s=net.initial();
    std::ifstream in(argv[2]);
    int n=std::stoi(argv[3]);
    std::vector<double> x(n+1);
    for (auto& v:x) if (!(in>>v) || !std::isfinite(v)) throw std::runtime_error("Missing sample");
    if (std::abs(x.front()-x.back())>1.e-10) throw std::runtime_error("Non-periodic sweep");
    const auto total=[&](){ return std::accumulate(s.v.begin(),s.v.end(),0.); };
    const auto first=total();
    double drift=0;
    const double h=1./n;
    std::cout<<"phase_s,P_LV,V_LV,Mean_Q_AV\n"<<std::setprecision(15);
    for (int b=0;b<11;++b) for (int j=1;j<=n;++j) {
        // Symmetric volume split. RK4 recomputes algebraic fields from v
        // at the start of each step. Do not reuse stale endpoint pressures.
        const double half=.5*scale*(x[j]-x[j-1]);
        s.v[0]-=half; s.v[1]+=half;
        s=net.step(b+j*h,h,s);
        const auto& u=cfg.nodes[1];
        const double E=(s.p[1]-u.pext)/(s.v[1]-u.v0);
        s.v[0]-=half; s.v[1]+=half;
        drift=std::max(drift,std::abs(total()-first));
        if (b==10) std::cout<<j*h<<','<<s.p[1]+E*half<<','<<s.v[1]<<','<<s.qmean[0]<<'\n';
    }
    if (drift>1.e-7 || !std::cout) throw std::runtime_error("Mass or file error");
    std::cerr<<"SWEEP "<<n<<" drift "<<drift<<'\n';
}
