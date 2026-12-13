// Mynard et al., 2012. Compare two maximum-area hypotheses on the
// severe trace only. Integrate the actual EON q state and its RK stage means.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <vector>

using namespace eon::cardio;

struct Sample { int x; double dp; };

int main() {
    std::string line;
    if (!std::getline(std::cin, line) ||
        line.substr(0, line.find('\r')) != "case,pixel,dp_mmHg,area_cm2")
        throw std::runtime_error("Wrong Fig. 4 header");
    std::vector<Sample> data;
    while (std::getline(std::cin, line)) {
        if (line.rfind("severe,",0) != 0) continue;
        std::replace(line.begin(),line.end(),',',' ');
        std::istringstream in(line);
        std::string group;
        Sample s{};
        if (!(in >> group >> s.x >> s.dp) || !std::isfinite(s.dp) ||
            s.x != 1429 + 2*static_cast<int>(data.size()))
            throw std::runtime_error("Invalid severe trace");
        data.push_back(s);
    }
    if (data.size()!=204 || data.front().dp!=0) throw std::runtime_error("Incomplete trace");
    Config cfg;
    cfg.rk4=true;
    Node up, down;
    up.name="Up";
    down.name="Down";
    up.activation=down.activation=Activation::pressure;
    cfg.nodes={up,down};
    Branch valve;
    valve.name="AV";
    valve.from=up.name;
    valve.to=down.name;
    cfg.branches={valve};
    std::cout << "mst,length_cm,n,pixel,zeta,area_cm2,q_ml_s,volume_ml\n" << std::setprecision(15);
    for (double mst : {.15,.10}) for (double length : {.5,1.,2.}) for (int n : {64,128}) {
        cfg.branches[0].dynamic_valve=MynardValve{6.8*mst,0,length,.0002,.0002,1.06,0};
        cfg.nodes[0].pext=0;
        auto y=Network(cfg).initial();
        double volume=0;
        const double h=2*.2/148/n;
        for (std::size_t j=0; j<data.size(); ++j) {
            if (j>0) for (int i=0; i<n; ++i) {
                cfg.nodes[0].pext=data[j-1].dp+(data[j].dp-data[j-1].dp)*(i+.5)/n;
                y=Network(cfg).step(((j-1)*n+i+1)*h,h,y);
                volume+=h*y.qmean.at(0);
            }
            std::cout << mst << ',' << length << ',' << n << ',' << data[j].x << ','
                      << y.motion.at(0) << ',' << y.motion.at(0)*mst*6.8 << ','
                      << y.q.at(0) << ',' << volume << '\n';
        }
    }
    return std::cout ? 0 : 1;
}
