#include <eoncardio0d/experimental/phase_adjoint.hpp>
#include <iostream>
using namespace eon::cardio::phase;
// A small synthetic two-variable inverse qualification, not a clinical
// or published inverse problem. Recover positive parameters in log coordinates.
void check(bool x,const char* m){if(!x)throw std::runtime_error(m);}
Config config(double log_r,double log_c){
    return {{"a","b","c"},{{"ab",0,1,2.*std::exp(log_r),false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
      {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
       {"eject",.3,{{std::exp(log_c),-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
}
int main(){
    const Grid grid{{60,40},Scheme::trapezoidal};
    const std::vector<Parameter> params={{ParameterKind::relative_resistance,0,all_phases},{ParameterKind::relative_compliance,0,1}};
    const std::vector<Objective> obs={
        {"ejection pressure",{{1,0,ObservableKind::pressure,0,0.,1.,LossKind::linear}}},
        {"ejection transport",{{1,40,ObservableKind::transport,0,0.,1.,LossKind::linear}}},
        {"held-out pressure",{{0,30,ObservableKind::pressure,2,0.,1.,LossKind::linear}}}};
    // Generate target scalars using only the primal solver and its native ledger.
    const double truth_r=std::log(1.15),truth_c=std::log(.85);
    const auto measure=[&](const Config& c){
        Vector y(3);unsigned j=0;std::size_t active=all_phases;
        const auto orbit=Network(c).periodic(20.,grid,[&](std::size_t k,double,const State& x){
            if(k!=active){j=0;active=k;}else ++j;
            if(k==1&&j==0)y[0]=x.p[0];
            if(k==0&&j==30)y[2]=x.p[2];
        });
        y[1]=orbit.cycle.net_ml[0];return y;
    };
    const auto targets=measure(config(truth_r,truth_c));
    Vector x{0.,0.};
    const auto residual=[&](const Vector& z){
        const auto y=measure(config(z[0],z[1]));
        return std::hypot(y[0]-targets[0],y[1]-targets[1]);
    };
    const double initial=residual(x);
    double det_min=std::numeric_limits<double>::infinity();unsigned iterations=0;
    // Bounded damped 2x2 Newton, using only two training observables.
    const std::vector<Objective> training{obs[0],obs[1]};
    for(;iterations<15;++iterations){
        const auto out=periodic_adjoint(Network(config(x[0],x[1])),20.,grid,params,training);
        Vector f{out.objectives[0].value-targets[0],out.objectives[1].value-targets[1]};
        if(std::hypot(f[0],f[1])<1e-11)break;
        const auto& a=out.objectives[0].gradient;const auto& b=out.objectives[1].gradient;
        const double det=a[0]*b[1]-a[1]*b[0];
        det_min=std::min(det_min,std::abs(det));
        check(std::isfinite(det)&&std::abs(det)>1e-6,"Locally unidentifiable inverse");
        const Vector delta{(-f[0]*b[1]+a[1]*f[1])/det,(b[0]*f[0]-a[0]*f[1])/det};
        const double old=residual(x);bool accepted=false;
        for(double scale=1.;scale>=1./1024.;scale*=.5){
            Vector y{x[0]+scale*delta[0],x[1]+scale*delta[1]};
            if(std::abs(y[0])>.7||std::abs(y[1])>.7)continue;
            if(residual(y)<old){x=std::move(y);accepted=true;break;}
        }
        check(accepted,"Inverse line search failed");
    }
    const double error=std::max(std::abs(x[0]-truth_r),std::abs(x[1]-truth_c));
    const double held=std::abs(measure(config(x[0],x[1]))[2]-targets[2]);
    check(iterations<15&&residual(x)<1e-10&&error<1e-8&&held<1e-8,"Synthetic parameter recovery failed");
    std::cout.precision(17);
    std::cout<<"iterations="<<iterations<<" initial_residual="<<initial<<" final_residual="<<residual(x)
        <<" max_log_parameter_error="<<error<<" heldout_error="<<held<<" min_abs_jacobian_determinant="<<det_min<<'\n';
}
