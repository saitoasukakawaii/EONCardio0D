#include "floquet_lapack.hpp"
#include <iomanip>
#include <iostream>
using namespace eon::cardio::experimental;
namespace {
using Matrix=std::vector<std::vector<double>>;
using C=std::complex<double>;
using Verdict=FloquetLapackSpectrum::Verdict;
void check(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
void match(const FloquetLapackSpectrum& s,const std::vector<C>& expected){
    check(s.multipliers.size()==expected.size(),"spectrum cardinality");
    std::vector<bool> used(expected.size());
    for(const auto& x:s.multipliers){
        double error=std::numeric_limits<double>::infinity();std::size_t k=expected.size();
        for(std::size_t j=0;j<expected.size();++j)if(!used[j]&&std::abs(x-expected[j])<error){
            k=j;error=std::abs(x-expected[j]);
        }
        check(k<expected.size()&&error<=1e-11*(1+std::abs(x)),"analytic eigenvalue mismatch");used[k]=true;
    }
}
}
int main(){
    const Matrix stable{{.6,.7,0.},{0.,.4,.5},{0.,0.,.2}};
    const auto s=checked_floquet_spectrum(stable);match(s,{{.6,0},{.4,0},{.2,0}});
    check(s.norm_bound>1.&&s.verdict==Verdict::estimated_stable,"stable nonnormal estimate");
    const Matrix block{{.4,-.3,0.,0.},{.3,.4,0.,0.},{0.,0.,1.2,0.},{0.,0.,0.,-.2}};
    // Two orthogonal plane rotations mix all four physical coordinates.
    Matrix q{{.8,0.,-.6,0.},{0.,.6,0.,-.8},{.6,0.,.8,0.},{0.,.8,0.,.6}},a(4,std::vector<double>(4));
    for(std::size_t i=0;i<4;++i)for(std::size_t j=0;j<4;++j)
        for(std::size_t k=0;k<4;++k)for(std::size_t l=0;l<4;++l)a[i][j]+=q[i][k]*block[k][l]*q[j][l];
    const auto u=checked_floquet_spectrum(a);match(u,{{.4,.3},{.4,-.3},{1.2,0},{-.2,0}});
    check(u.verdict==Verdict::estimated_unstable,"unstable complex-pair estimate");
    const auto neutral=checked_floquet_spectrum({{1.,0.,0.},{0.,.5,0.},{0.,0.,.2}});
    check(neutral.verdict==Verdict::inconclusive,"neutral spectrum must not be classified");
    const auto defective=checked_floquet_spectrum({{1.1,1e8,0.},{0.,1.1,0.},{0.,0.,.2}});
    check(defective.min_condition<1e-6&&defective.verdict==Verdict::inconclusive,"defective estimate must be withheld");
    const auto zero=checked_floquet_spectrum(Matrix(3,std::vector<double>(3)));
    check(zero.spectral_radius==0.&&zero.verdict==Verdict::norm_stable,"zero spectrum");
    bool rejected=false;
    try{(void)checked_floquet_spectrum({{1.,2.},{3.}});}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"invalid matrix accepted");rejected=false;
    try{(void)checked_floquet_spectrum({{std::numeric_limits<double>::infinity()}});}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"nonfinite matrix accepted");
    std::cout<<std::setprecision(17)<<"EON_FLOQUET stable_rho "<<s.spectral_radius
        <<" unstable_rho "<<u.spectral_radius<<" max_residual "<<std::max(s.max_residual,u.max_residual)
        <<" defective_rcond "<<defective.min_condition<<'\n';
}
