// Fixed-gradient controls for the LV volume audit of Mynard et al. Fig. 4.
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

void run(const std::vector<Sample>& data, const std::string& name,
         double mst, double rate, int start, int count) {
    if (static_cast<int>(data.size())!=count || data.front().dp!=0)
        throw std::runtime_error("Incomplete trace");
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
    for (int n : {64,128}) {
        cfg.branches[0].dynamic_valve=MynardValve{6.8*mst,0,1.,rate,rate,1.06,0};
        cfg.nodes[0].pext=0;
        auto y=Network(cfg).initial();
        double volume=0;
        const double h=2*.2/148/n;
        for (std::size_t j=0; j<data.size(); ++j) {
            if (data[j].x!=start+2*static_cast<int>(j))
                throw std::runtime_error("Invalid pressure grid");
            if (j>0) for (int i=0; i<n; ++i) {
                cfg.nodes[0].pext=data[j-1].dp+(data[j].dp-data[j-1].dp)*(i+.5)/n;
                y=Network(cfg).step(((j-1)*n+i+1)*h,h,y);
                volume+=h*y.qmean.at(0);
            }
            std::cout << name << ',' << n << ',' << data[j].x << ','
                      << y.q.at(0) << ',' << volume << '\n';
        }
    }
}

int main() {
    std::string line;
    if (!std::getline(std::cin,line) ||
        line.substr(0,line.find('\r')) != "case,pixel,dp_mmHg,area_cm2")
        throw std::runtime_error("Wrong Fig. 4 header");
    std::vector<Sample> normal,mild;
    while (std::getline(std::cin,line)) {
        std::replace(line.begin(),line.end(),',',' ');
        std::istringstream in(line);
        std::string group;
        Sample s{};
        if (!(in >> group >> s.x >> s.dp) || !std::isfinite(s.dp))
            throw std::runtime_error("Invalid pressure sample");
        if (group=="normal") normal.push_back(s);
        else if (group=="mild") mild.push_back(s);
        else if (group!="severe") throw std::runtime_error("Unknown group");
    }
    std::cout << "case,n,pixel,q_ml_s,volume_ml\n" << std::setprecision(15);
    run(normal,"normal",1.,.012,248,59);
    run(mild,"mild",.5,.001,838,162);
    return std::cout ? 0 : 1;
}
