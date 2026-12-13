// Use the same YAML with the CLI or GUI. The paper driver only changes the
// sampling grid to cover 30 s including the final partial beat.
#include <eoncardio0d/cardio.hpp>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
using namespace eon::cardio;

void run(const std::filesystem::path& inputs, const std::string& name, const std::filesystem::path& out) {
    Network net(load_config(inputs/(name+".yaml")));
    State y=net.initial();
    auto volume = [&](){return std::accumulate(y.v.begin(),y.v.end(),0.0);};
    const double initial = volume();
    double drift=0;
    std::ofstream f(out/(name+".csv"));
    f.exceptions(std::ios::failbit|std::ios::badbit);
    f << std::setprecision(15)
      << "t,Pao,Qsa,Psys,Qsv,Pra,Vrv,Ppa,Qpa,Ppul,Qpv,Pla,Vlv\n";
    auto write = [&](double t) {
        f << t;
        for (double x : {y.p[0],y.q[1],y.p[1],y.q[2],y.p[2],y.v[3],
                         y.p[4],y.q[5],y.p[5],y.q[6],y.p[6],y.v[7]})
            f << ',' << x;
        f << '\n';
    };
    write(0.);
    constexpr int stride=4, n=29999*stride;
    constexpr double dt=30./n;
    for (int i=1;i<=n;++i) {
        y=net.step(i*dt,dt,y);
        drift=std::max(drift,std::abs(volume()-initial));
        if (i%stride==0) write(i*dt);
    }
    std::cout << name << " drift_mL " << drift << '\n';
    if (drift>1e-7) throw std::runtime_error("Volume drift");
}

int main(int argc,char** argv) {
    if (argc!=3) return 1;
    std::filesystem::create_directories(argv[2]);
    for (std::string name : {"linear","nominal","compliant","stiff","reflux","arteriosclerosis"}) {
        run(argv[1],name,argv[2]);
        run(argv[1],"source_"+name,argv[2]);
    }
}
