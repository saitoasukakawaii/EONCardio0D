// Liang & Liu 2005, Eqs. 2 and 4-7, driven by paired ventricular volume observations.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
using namespace eon::cardio;

// Es is absent from Tables 2-3. Keep the archived value as a sensitivity
// assumption only. The volume diagnostic in check.py eliminates Es entirely.
constexpr double period=.8, septum=45.;
double peak_time(bool sorted) {
    const double lower=sorted?.2259:.4299, upper=sorted?.4299:.2259;
    return lower+(upper-lower)*std::pow(1.1,4)/(std::pow(1.1/period,4)+1.);
}
// The reference cycle is the measured cycle, so ts0 = ts in Eq. (2).
double wall(double t, double amplitude, double base, double fs, double ts) {
    const double charge=-std::expm1(-std::min(t,ts)/.4);
    return base/fs + amplitude*fs*charge*std::exp(-std::max(0.,t-ts)/.02);
}

void evaluate(int ms, double rv, double lv, double edv, bool sorted, bool scale_rv) {
    const double ts=peak_time(sorted);
    const double el=wall(.001*ms,6.,.07,1-edv/380,ts);
    const double er=wall(.001*ms,1.2,.05,scale_rv?1-edv/380:1.,ts);
    const char* label=sorted?(scale_rv?"ordered_both":"ordered"):"printed";
    // EON uses Es = kappa_L eL + kappa_R eR. Both coefficients are
    // recalculated for this pressure query to recover a constant Es=45.
    Config cfg;
    cfg.rk4=true;
    cfg.hr=60/period;
    cfg.hearts.push_back({"Heart","LA","LV","RA","RV",0,1,40,0});
    auto add=[&](std::string name,double e,double volume) {
        Node n;
        n.name=name;
        n.activation=Activation::mynard;
        n.ep=e;
        n.vinit=volume;
        n.kappa=septum/(el+er);
        n.tau1=n.tau2=.1;
        n.m1=n.m2=2;
        cfg.nodes.push_back(n);
    };
    // Zero-volume atria fill the unused API slots. No circulation or flow.
    add("LA",.1,0);
    add("RA",.1,0);
    add("LV",el,lv);
    add("RV",er,rv);
    const auto y=Network(cfg).initial();
    std::cout << label << ',' << ms << ',' << ts << ',' << el << ','
              << er << ',' << y.p[2] << ',' << y.p[3] << '\n';
}

int main(int argc,char** argv) {
    if (argc!=2) return 1;
    std::ifstream input(argv[1]);
    std::string header;
    std::getline(input,header);
    std::cout << std::setprecision(15) << "case,ms,ts,eL,eR,P_LV,P_RV\n";
    int ms,count=0;
    char a,b,c,d;
    double rv,lv,pl,pr,edv=0;
    while (input>>ms>>a>>lv>>b>>rv>>c>>pl>>d>>pr) {
        if (a!=',' || b!=',' || c!=',' || d!=',' || ms!=8*count++)
            throw std::runtime_error("Volume trace");
        if (!ms) edv=lv;
        evaluate(ms,rv,lv,edv,false,false);
        evaluate(ms,rv,lv,edv,true,false);
        evaluate(ms,rv,lv,edv,true,true);
    }
    return count==100 ? 0 : 2;
}
