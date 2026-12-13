// Fig. 13. Record all 30 000 observations, including the last half beat.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

int main(int argc, char **argv) {
    if (argc!=2) return 1;
    using namespace eon::cardio;
    Network net(load_config(argv[1]));
    auto y=net.initial();
    auto mass=[&](){return std::accumulate(y.v.begin(),y.v.end(),0.);};
    const double v0=mass();
    double drift=0;
    constexpr int stride=4, n=29999*stride;
    constexpr double h=30./n;
    std::cout<<"t,Pao,Qsa,Ppul,Qpa,Vlv,Ppa\n"<<std::setprecision(16);
    for (int k=0;k<=n;++k) {
        if (k) y=net.step(h*k,h,y);
        drift=std::max(drift,std::abs(mass()-v0));
        if (k%stride) continue;
        std::cout<<k*h;
        for (double x : {y.p.at(0),y.q.at(1),y.p.at(5),y.q.at(5),y.v.at(7),y.p.at(4)})
            std::cout<<','<<x;
        std::cout<<'\n';
    }
    if (!std::cout || drift>1e-7) throw std::runtime_error("Output or mass balance");
    std::cerr<<std::setprecision(15)<<drift<<'\n';
}
