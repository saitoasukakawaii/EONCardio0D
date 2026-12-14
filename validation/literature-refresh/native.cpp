#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
using namespace eon::cardio;
int main(int argc,char** argv) {
    if(argc!=3) throw std::invalid_argument("native config steps_per_beat");
    auto cfg=load_config(argv[1]);
    const int steps=std::stoi(argv[2]);
    if(steps<800 || steps%800!=0) throw std::invalid_argument("steps must be a multiple of 800");
    Network net(cfg);
    auto y=net.initial();
    const double h=0.8/static_cast<double>(steps);
    const int stride=steps/800;
    std::cout<<std::setprecision(17)<<"beat,ms";
    for(const auto& v:cfg.nodes) std::cout<<",v_"<<v.name;
    for(const auto& v:cfg.nodes) std::cout<<",p_"<<v.name;
    for(const auto& v:cfg.branches) std::cout<<",q_"<<v.name;
    std::cout<<",inventory_error\n";
    double drift=0.0;
    for(int b=1;b<=15;++b) {
        for(int j=1;j<=steps;++j) {
            y=net.step(static_cast<double>(j)*h,h,y);
            drift=std::max(drift,std::abs(std::accumulate(y.v.begin(),y.v.end(),0.0)-5200.0));
            if((b==1 || b==15) && j%stride==0) {
                std::cout<<b<<','<<j/stride;
                for(const auto& a:{y.v,y.p,y.q}) for(double x:a) std::cout<<','<<x;
                std::cout<<','<<drift<<'\n';
            }
        }
    }
}
