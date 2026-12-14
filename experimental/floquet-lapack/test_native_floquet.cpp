#include <eoncardio0d/experimental/native_floquet_lapack.hpp>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
int main(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 10}
 - {type: C, name: M1, C: 1, Vinit: 7.5}
 - {type: C, name: M2, C: 1, Vinit: 5}
 - {type: C, name: M3, C: 1, Vinit: 2.5}
 - {type: Pressure, name: B, P: 0}
 - {type: R, name: R1, from: A, to: M1, R: 1}
 - {type: R, name: R2, from: M1, to: M2, R: 1}
 - {type: R, name: R3, from: M2, to: M3, R: 1}
 - {type: R, name: R4, from: M3, to: B, R: 1}
)YAML");
    HybridNetwork net(cfg);
    const auto initial=net.initial();
    const std::vector<NativeRequest> requests{
        {.2,NativeRequestKind::smooth,"",""},
        {.5,NativeRequestKind::smooth,"",""},
        {1.,NativeRequestKind::smooth,"",""}};
    const auto trajectory=native_trajectory(net,initial,requests);
    const auto n=net.names().size();
    Matrix basis(n,Vector(3)),left(3,Vector(n));
    const std::vector<std::size_t> indices{net.dof("V_M1"),net.dof("V_M2"),net.dof("V_M3")};
    for(std::size_t k=0;k<3;++k){basis[indices[k]][k]=1.;left[k][indices[k]]=1.;}
    const auto map=native_period_map(trajectory,1.,basis,left);
    const auto spectrum=native_floquet_lapack(map);
    // Independent discrete solution of the tridiagonal chain:
    // lambda_k = -2 + 2 cos(k pi/4); BE map = product (1-h lambda_k)^-1.
    const double pi=std::acos(-1.);
    Vector expected,actual;
    for(unsigned k=1;k<=3;++k){
        const double lambda=-2+2*std::cos(static_cast<double>(k)*pi/4);
        double mu=1.;for(double h:{.2,.3,.5})mu/=1-h*lambda;
        expected.push_back(mu);
    }
    for(const auto& x:spectrum.multipliers){
        if(std::abs(x.imag())>1e-11)throw std::runtime_error("Unexpected complex RC mode");
        actual.push_back(x.real());
    }
    std::sort(expected.begin(),expected.end());std::sort(actual.begin(),actual.end());
    if(actual.size()!=3)throw std::runtime_error("Missing reduced RC modes");
    double error=0.;
    for(std::size_t k=0;k<3;++k)error=std::max(error,std::abs(actual[k]-expected[k]));
    if(error>1e-10||spectrum.verdict==FloquetLapackSpectrum::Verdict::inconclusive||
       spectrum.verdict==FloquetLapackSpectrum::Verdict::estimated_unstable)
        throw std::runtime_error("Native 3D phase spectrum mismatch");
    std::cout<<std::setprecision(17)<<"EON_NATIVE_FLOQUET_3D "<<actual[0]<<" "<<actual[1]
        <<" "<<actual[2]<<" max_error "<<error<<'\n';
}
