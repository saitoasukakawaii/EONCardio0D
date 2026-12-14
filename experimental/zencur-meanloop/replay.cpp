#include "model.hpp"
#include <iomanip>
#include <iostream>
#include <string>
using namespace eon::cardio::experimental::meanloop;
int main(int argc,char** argv) {
    if(argc!=2) return 2;
    const int n=std::stoi(argv[1]); if(n!=20 && n!=40) return 2;
    const double h=1./n;
    std::cout<<std::setprecision(17)<<"case,t,ES,ED,Va,Vv,S,external,refill,Pa,Pv,HR,CO,cap,refill_flow\n";
    for(int c=0;c<4;++c) {
        Model m; State x{20,40,980,4020,.5,0,0};
        if(c==1) {x[3]=3520; m.contractility_scale=.8;}
        for(int i=0;i<=300*n;++i) {
            if(i==100*n && c==3) {m.reference_cvp=m.observe(x).pv; m.refill_gain=1.5;}
            if(i%n==0) {
                const auto o=m.observe(x);
                std::cout<<c<<','<<i/n; for(double v:x) std::cout<<','<<v;
                std::cout<<','<<o.pa<<','<<o.pv<<','<<60*o.hz<<','<<.06*o.co<<','<<o.cap<<','<<o.refill<<'\n';
            }
            if(i==300*n) break;
            const double flow=(c>=2 && i>=100*n && i<150*n)?-5.0:0.0;
            x=rk4(m,x,h,flow);
        }
    }
}
