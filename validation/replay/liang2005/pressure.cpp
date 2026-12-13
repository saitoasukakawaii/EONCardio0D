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

constexpr double period=.75, septum=45.;
double peak_time(double T) {
    return .20 + (.37-.20)*std::pow(.30,4)/
                 (std::pow(.30/T,4)+std::pow(.318,4));
}
double wall(double t, double peak, double base, double tc, double tr,
            double delay, double fs, double ts0) {
    const double ts=peak_time(period);
    double age=std::fmod(t-delay+period,period);
    const double charge=-std::expm1(-std::min(age,ts)/tc);
    const double shape=charge*(-std::expm1(-ts0/tc))/(-std::expm1(-ts/tc));
    return base/fs + peak*fs*shape*std::exp(-std::max(0.,age-ts)/tr);
}

void evaluate(int ms, double rv, double lv, double edv, double ts0, const char* label) {
    const double el=wall(ms*.001,6.5,.1,.08,.04,0,1-edv/900,ts0);
    const double er=wall(ms*.001,1.5,.033,.08,.04,-.02,1,ts0);
    // EON uses Es = kappa_L eL + kappa_R eR. Both coefficients are
    // recalculated for this pressure query to recover a constant Es=45.
    Config cfg;
    cfg.rk4=true;
    cfg.hr=80;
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
    std::cout << label << ',' << ms << ',' << lv << ',' << rv << ',' << el << ','
              << er << ',' << y.p[2] << ',' << y.p[3] << '\n';
}

int main(int argc,char** argv) {
    if (argc!=2) return 1;
    std::ifstream input(argv[1]);
    std::string header;
    std::getline(input,header);
    std::cout << std::setprecision(15) << "case,ms,LV_mL,RV_mL,eL,eR,P_LV,P_RV\n";
    int ms,count=0;
    char a,b;
    double ry,ly,edv=0;
    while (input>>ms>>a>>ry>>b>>ly) {
        if (a!=',' || b!=',' || ms!=25*count++) throw std::runtime_error("Volume trace");
        const double lv=(530-ly)*80/146;
        const double rv=(530-ry)*80/146;
        if (!ms) edv=lv;
        evaluate(ms,rv,lv,edv,peak_time(period),"nominal");
        evaluate(ms,rv,lv,edv,peak_time(.8),"reference_75bpm");
    }
    return count==30 ? 0 : 2;
}
