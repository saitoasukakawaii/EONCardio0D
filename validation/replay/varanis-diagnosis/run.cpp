// Varanis 2026. Keep the paper sampling grid while accumulating flow on every RK4 step.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
using namespace eon::cardio;

int main(int argc, char** argv) {
    if (argc != 4) return 1;
    Network net(load_config(argv[1]));
    State y = net.initial();
    const int stride = std::stoi(argv[3]);
    if (stride != 4 && stride != 8) return 1;
    const int n = 29999 * stride;
    const double dt = 30./n;
    std::ofstream f(argv[2]);
    f.exceptions(std::ios::badbit | std::ios::failbit);
    f << std::setprecision(17) << "t,Pao,Vlv,Vrv,Vao,forward,reverse,mitral,systemic\n";
    auto total = [&](){return std::accumulate(y.v.begin(), y.v.end(), 0.);};
    const double volume = total(), vlv = y.v.at(7), vao = y.v.at(0);
    double forward=0., reverse=0., mitral=0., systemic=0., mass=0., lv_err=0., ao_err=0.;
    auto write = [&](double t) {
        f << t << ',' << y.p[0] << ',' << y.v[7] << ',' << y.v[3] << ',' << y.v[0]
          << ',' << forward << ',' << reverse << ',' << mitral << ',' << systemic << '\n';
    };
    write(0.);
    for (int i=1; i<=n; ++i) {
        y = net.step(i*dt, dt, y);
        forward += dt*y.qmean.at(0);
        reverse += y.qmean.size()==9 ? dt*y.qmean.at(8) : 0.;
        mitral += dt*y.qmean.at(7);
        systemic += dt*y.qmean.at(1);
        mass = std::max(mass,std::abs(total()-volume));
        lv_err = std::max(lv_err,std::abs(y.v[7]-vlv-mitral+forward-reverse));
        ao_err = std::max(ao_err,std::abs(y.v[0]-vao-forward+reverse+systemic));
        if (i%stride==0) write(i*dt);
    }
    if (!(mass<1e-7 && lv_err<1e-7 && ao_err<1e-7))
        throw std::runtime_error("Total, LV or aortic volume imbalance");
    std::cout << std::setprecision(17) << mass << ' ' << lv_err << ' ' << ao_err << '\n';
}
