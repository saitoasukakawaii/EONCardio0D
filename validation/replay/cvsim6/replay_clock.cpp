// EON driven solely by the native pacemaker, with no waveform-derived shifts.
// Input clock rows give the phase at the integer boundaries of nominal beats.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>

using namespace eon::cardio;

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    const auto cfg = load_config(argv[1]);
    Network net(cfg);
    auto y=net.initial();
    const int n=cfg.steps_per_cycle;
    const double dt=60./cfg.hr/n;
    std::string line;
    std::getline(std::cin,line);
    double shift=0;
    std::cout<<"phase_s,P_LV,P_SA,P_SV,P_RV,P_PA,P_PV,V_LV,V_SA,V_SV,V_RV,V_PA,V_PV,Q_AV,Q_SYS,Q_TV,Q_PUL,Q_LUNG,Q_MV\n"
             <<std::setprecision(15);
    for(int beat=1;beat<=24;++beat) {
        int k;
        double elapsed,phase,ms;
        if(!std::getline(std::cin,line)) throw std::runtime_error("Missing clock data");
        std::replace(line.begin(),line.end(),',',' ');
        std::istringstream row(line);
        if(!(row>>k>>elapsed>>phase>>ms) || k!=beat ||
           std::abs(elapsed-beat*n*dt)>1e-9 || !(std::abs(ms)<1))
            throw std::runtime_error("Invalid native clock row");
        for(int j=1;j<=n;++j) {
            // The phase change occurs in passive diastole. The elapsed step
            // stays dt, only the activation argument is set by the clock.
            y=net.step(j*dt+shift,dt,y);
            if(beat!=24) continue;
            std::cout<<j*dt;
            for(const auto* vec : {&y.p,&y.v,&y.q})
                for(double value : *vec) std::cout<<','<<value;
            std::cout<<'\n';
        }
        shift=ms/1000.;
    }
}
