#include "filling.hpp"
#include <array>
#include <iomanip>
#include <iostream>
using eon::cardio::experimental::Filling;
int main() {
    // R, CVP and ESV are prescribed synthetic fixtures, not fitted paper inputs.
    const std::array<std::array<double,3>,6> cases{{
        {{.05,5.,10.}},{{.2,8.,12.}},{{.05,12.,15.}},
        {{.1,0.,3.}},{{.1,5.,40.}},{{.05,5.,7.14+std::log1p(5./2.03)/.066}}
    }};
    std::cout<<std::setprecision(17)<<"case,t,volume\n";
    for (std::size_t i=0;i<cases.size();++i) {
        const auto [r,p,v]=cases[i];
        Filling law; law.resistance=r;
        const double a=law.advance(v,p,.4), b=law.advance(a,p,.6);
        if (std::abs(b-law.advance(v,p,1.))>1e-10) return 2;
        for (int j=0;j<=200;++j) {
            const double t=j/200.;
            std::cout<<i<<','<<t<<','<<law.advance(v,p,t)<<'\n';
        }
    }
    try { Filling{}.advance(1.,5.,-1.); return 3; }
    catch (const std::invalid_argument&) {}
}
