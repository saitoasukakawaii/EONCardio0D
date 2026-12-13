// Conditional pressure reconstruction. Unknown common pressure reference is
// applied to both outputs, after solving the transmural septal equations.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using namespace eon::cardio;
int main() {
    int ms, both, n=0;
    double vl, vr, edv, peak_ms, offset;
    std::cout << std::setprecision(16);
    while (std::cin >> ms >> vl >> vr >> edv >> peak_ms >> offset >> both) {
        if (ms<0 || ms>=800 || edv<=0 || edv>=380 || !(peak_ms>0 && peak_ms<800))
            throw std::invalid_argument("invalid pressure query");
        const double wave = -std::expm1(-std::min(double(ms),peak_ms)/400.)*
                            std::exp(-std::max(ms-peak_ms,0.)/20.);
        const double fs=1-edv/380., fr=both?fs:1.;
        const double el=.07/fs+6*fs*wave, er=.05/fr+1.2*fr*wave;
        Config cfg;
        cfg.hr=75;
        cfg.rk4=true;
        cfg.hearts.push_back({"Heart","LA","LV","RA","RV",0,1,40,0});
        auto add=[&](const char* name,double e,double v) {
            Node u;
            u.name=name;
            u.activation=Activation::mynard;
            u.ep=e;
            u.vinit=v;
            u.kappa=45/(el+er);
            u.tau1=u.tau2=.1;
            u.m1=u.m2=2;
            cfg.nodes.push_back(u);
        };
        add("LA",.1,0);
        add("RA",.1,0);
        add("LV",el,vl);
        add("RV",er,vr);
        auto y=Network(cfg).initial();
        std::cout << ms << ' ' << y.p[2]+offset << ' ' << y.p[3]+offset << '\n';
        ++n;
    }
    return n>0 && std::cin.eof() && std::cout ? 0 : 2;
}
