#include <eoncardio0d/experimental/feedback_sensitivity.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
void check(bool ok,const char* what){if(!ok)throw std::runtime_error(what);}
int main(){
    FeedbackStudy study;
    study.config=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: S, P: 80}
 - {type: C, name: A, C: 2, Vinit: 20}
 - {type: R, name: feed, from: S, to: A, R: 3}
)YAML");
    study.controls.control_dt=.125;study.controls.max_dt=.005;
    study.bindings={{"r","S","feed",HybridEffector::resistance_scale,100,.1,.025,.5,.25,.25,3}};
    study.parameters={{"r",FeedbackParameter::gain,.01,.05},{"r",FeedbackParameter::tau,.2,.8,eonopt::Scale::logarithmic}};
    study.observations={{"feedback_r_applied",.875},{"feedback_r_applied",1.25},{"V_A",1.25},{"I_feed",1.25}};
    FeedbackSensitivityModel model(study);
    const eonopt::Vector physical{.025,.5};
    const auto unit=model.space().normalize(physical);
    eonopt::Evaluator evaluator(model.space(),[&](const eonopt::Vector& p){return model.evaluate(p);},32);
    const auto y=evaluator.evaluate(unit);
    const auto J=eonopt::jacobian_from_baseline(evaluator,unit,y,1e-5,true);
    double derivative_error=0.,state_error=0.;
    for(std::size_t i=0;i<2;++i){
        const double t=study.observations[i].time_s-.375;
        const double expected=1+20*physical[0]*(-std::expm1(-t/physical[1]));
        const double dg=20*(-std::expm1(-t/physical[1]));
        const double dt=-20*physical[0]*t*std::exp(-t/physical[1])/(physical[1]*physical[1]);
        state_error=std::max(state_error,std::abs(y[i]-expected));
        derivative_error=std::max({derivative_error,std::abs(J[i][0]-dg),std::abs(J[i][1]-dt)});
    }
    check(state_error<1e-12&&derivative_error<1e-7,"Analytic effector derivative");
    // Independent piecewise BE formula with the exact same accepted grid.
    // The fixed output boundaries (.875,1.25) coincide with controller ticks.
    const auto analytic=[&](double gain,double tau){
        double V=20.,r=1.;
        for(int k=1;k<=10;++k){
            for(int i=0;i<25;++i)V=160+(V-160)/(1+.005/(6*r));
            r=1+20*gain*(-std::expm1(-std::max(0.,k*.125-.375)/tau));
        }
        return V;
    };
    const double independent=analytic(physical[0],physical[1]);
    check(std::abs(y[2]-independent)<1e-9&&std::abs(y[2]-20-y[3])<1e-7,"Analytic BE state and ledger");
    for(std::size_t j=0;j<physical.size();++j){
        auto p=physical,m=physical;const double h=1e-6;p[j]+=h;m[j]-=h;
        const double expected=(analytic(p[0],p[1])-analytic(m[0],m[1]))/(2*h);
        check(std::abs(J[2][j]-expected)<2e-5&&std::abs(J[2][j]-J[3][j])<1e-5,"Physical volume sensitivity");
    }
    // The Evaluator denormalizes the unit coordinates. Compare identical
    // physical floating-point inputs rather than requiring log/exp roundtrip
    // to preserve the last bit of the user-supplied tau.
    check(model.evaluate(model.space().denormalize(unit))==y,"Evaluation isolation");
    // EONOpt pattern search on a synthetic two-output identification.
    // No clinical parameter or inverse claim; each evaluation is fresh.
    // Use early and late response measurements for calibration: at
    // closely spaced late times gain and tau are strongly correlated.
    // Retain the original derivative checks and verify the fit on their
    // observation times as independent held-out synthetic outputs.
    auto calibration=study;
    calibration.observations={{"feedback_r_applied",.5},{"feedback_r_applied",2.}};
    FeedbackSensitivityModel fit(calibration);
    const eonopt::Vector truth{.032,.41};const auto target=fit.evaluate(truth);
    eonopt::OptimizeOptions options;options.max_evaluations=600;options.step_tolerance=1e-8;
    const auto result=eonopt::pattern_search(fit.space(),[&](const eonopt::Vector& p){
        const auto z=fit.evaluate(p);return std::pow(z[0]-target[0],2)+std::pow(z[1]-target[1],2);
    },physical,options);
    std::cout<<std::setprecision(17)<<"EON_FEEDBACK_FIT_DIAGNOSTIC gain "<<result.parameters[0]
             <<" tau "<<result.parameters[1]<<" cost "<<result.objective<<" calls "<<result.evaluations<<std::endl;
    const auto held=model.evaluate(result.parameters),held_truth=model.evaluate(truth);
    for(std::size_t i=0;i<held.size();++i)check(std::abs(held[i]-held_truth[i])<1e-4,"Held-out response");
    check(std::abs(result.parameters[0]-truth[0])<2e-4&&std::abs(result.parameters[1]-truth[1])<.01&&result.objective<1e-8,
          "Synthetic EONOpt fit");
    bool rejected=false;auto bad=study;bad.parameters.push_back(bad.parameters[0]);
    try{(void)FeedbackSensitivityModel(bad);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Duplicate mapping accepted");
    std::cout<<std::setprecision(17)<<"EON_FEEDBACK_SENSITIVITY command_error "<<state_error
             <<" derivative_error "<<derivative_error<<" BE_error "<<std::abs(y[2]-independent)
             <<" fit_gain "<<result.parameters[0]<<" fit_tau "<<result.parameters[1]
             <<" cost "<<result.objective<<" evaluations "<<result.evaluations<<'\n';
}
