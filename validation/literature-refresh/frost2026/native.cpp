#include <eoncardio0d/cardio.hpp>
#include <cmath>
#include <cstdlib>
#include <exception>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
using namespace eon::cardio;

int main(int argc, char** argv) {
    try {
        if (argc != 8) throw std::invalid_argument("usage: frost_rlc R C1 C2 L dt p1 p2");
        const double r=std::stod(argv[1]), c1=std::stod(argv[2]), c2=std::stod(argv[3]),
            l=std::stod(argv[4]), h=std::stod(argv[5]), p1=std::stod(argv[6]), p2=std::stod(argv[7]);
        for (double x : {r,c1,c2,l,h,p1,p2})
            if (!(std::isfinite(x) && x>0)) throw std::invalid_argument("invalid input");
        const auto stride=std::llround(.001/h);
        if (stride<=0 || std::abs(stride*h-.001)>1e-13) throw std::invalid_argument("invalid sample grid");
        Config cfg;
        cfg.rk4=true;
        Node a,b;
        a.name="up"; a.ep=1/c1; a.vinit=c1*p1;
        b.name="down"; b.ep=1/c2; b.vinit=c2*p2;
        cfg.nodes={a,b};
        Branch e;
        e.name="rl"; e.from="up"; e.to="down"; e.r=r; e.l=l;
        cfg.branches={e};
        const Network net(cfg);
        auto state=net.initial();
        double transport=0;
        std::cout<<std::setprecision(17)<<"t,p1,p2,q,v1,v2,transport\n";
        const auto emit=[&](double t){
            std::cout<<t<<','<<state.p.at(0)<<','<<state.p.at(1)<<','<<state.q.at(0)
                     <<','<<state.v.at(0)<<','<<state.v.at(1)<<','<<transport<<'\n';
        };
        emit(0);
        for (long long k=1;k<=100*stride;++k){
            state=net.step(k*h,h,state);
            transport+=h*state.qmean.at(0);
            if (k%stride==0) emit(k*h);
        }
        return 0;
    } catch(const std::exception& e) {
        std::cerr<<e.what()<<'\n';
        return 1;
    }
}
