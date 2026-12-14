#include <eoncardio0d/experimental/phase_matrix_free_trust.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace eon::cardio::phase;
namespace {
void check(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
void near(double a,double b,double tolerance,const char* message){
    check(std::isfinite(a)&&std::isfinite(b)&&
          std::abs(a-b)<=tolerance*(1.+std::max(std::abs(a),std::abs(b))),message);
}
template<class F>void reject(F&& f){
    bool caught=false;
    try{f();}catch(const std::invalid_argument&){caught=true;}
    check(caught,"Expected invalid input rejection");
}
Network model(){
    Config c;
    c.nodes={"a","b"};c.branches={{"ab",0,1,2.,false}};
    c.phases={{"rest",1.,{{2.,0.},{3.,0.}},{true}}};
    return Network(c);
}
std::vector<InverseVariable> variables(){
    return {{{ParameterKind::relative_compliance,0,all_phases},.8,-.7,.7,0.,0.,0.},
            {{ParameterKind::relative_compliance,1,all_phases},1.2,-.7,.7,0.,0.,0.}};
}
Objective training(){
    const double p=20./6.1;
    Objective out{"training",{}};
    // Redundant time samples with explicit aggregate weights, not independent
    // evidence. The analytic equilibrium has Ca=2.7 and Cb=3.4.
    for(unsigned i=0;i<48;++i){
        out.terms.push_back({0,i%41,ObservableKind::pressure,0,p,4./48.});
        out.terms.push_back({0,i%41,ObservableKind::volume,0,2.7*p,.25/48.});
    }
    out.terms.push_back({0,0,ObservableKind::flow,0,123.,0.});
    out.terms.push_back({0,10,ObservableKind::transport,0,-17.,0.});
    out.terms.push_back({0,40,ObservableKind::transport,0,0.,.5});
    out.terms.push_back({0,40,ObservableKind::flow,0,0.,.5});
    return out;
}
void accounting(const PhaseMatrixFreeTrustResult& fit){
    check(fit.native_evaluations==fit.trust.evaluations,"Evaluation accounting");
    check(fit.primal_trajectories==fit.native_evaluations,"One primal trajectory per point");
    check(fit.directional_actions==fit.trust.actions,"Directional action accounting");
    check(fit.transpose_actions==fit.native_evaluations+fit.directional_actions,"Transpose accounting");
    check(fit.evaluation.gradient==fit.trust.gradient,"Returned gradient identity");
    check(fit.evaluation.objective()==fit.trust.value,"Returned objective identity");
}
void compare_curvature(const Network& base,const Grid& grid){
    auto vars=variables();
    vars[0].prior=-.1;vars[0].penalty=.3;
    vars[1].prior=.15;vars[1].penalty=.7;
    const auto data=training();
    const PhaseMatrixFreeInverseProblem matrix_free(base,20.,grid,vars,data);
    const PhaseInverseProblem aggregate(base,20.,grid,vars,data);
    const Vector z{.2,-.1},direction{.6,-.4};
    const auto value=matrix_free.evaluate(z);
    const auto direct=aggregate.evaluate(z);
    near(value.inverse.data_loss,direct.data_loss,2e-10,"Aggregate data objective");
    near(value.inverse.regularization_loss,direct.regularization_loss,1e-14,"Prior objective");
    for(std::size_t j=0;j<z.size();++j)
        near(value.inverse.gradient[j],direct.gradient[j],2e-9,"Aggregate adjoint gradient");
    const double ca=2.*std::exp(.8*z[0]),cb=3.*std::exp(1.2*z[1]),p=20./(ca+cb);
    const double pa=-p*.8*ca/(ca+cb),pb=-p*1.2*cb/(ca+cb);
    const Vector a{2.*pa,2.*pb},b{.5*(.8*ca*p+ca*pa),.5*ca*pb};
    double ad=0.,bd=0.;
    for(std::size_t j=0;j<z.size();++j){ad+=a[j]*direction[j];bd+=b[j]*direction[j];}
    const auto actual=value.observation_operator->gauss_newton(direction,matrix_free.penalty());
    for(std::size_t j=0;j<z.size();++j)
        near(actual[j],a[j]*ad+b[j]*bd+vars[j].penalty*direction[j],2e-9,"Analytic curvature");
    check(value.weighted_residuals[96]==0.&&value.weighted_residuals[97]==0.,"Zero weights");
}
} // namespace

int main(){
    double max_coordinate_error=0.,max_projected_gradient=0.;
    std::size_t max_evaluations=0,max_actions=0;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{40},scheme};
        const auto base=model();
        const auto vars=variables();
        const auto data=training();
        check(data.terms.size()==100,"Large observation fixture");
        compare_curvature(base,grid);
        const PhaseMatrixFreeInverseProblem problem(base,20.,grid,vars,data);
        eonopt::TrustOptions options;
        options.gradient_tolerance=1e-7;options.cg_relative_tolerance=1e-10;
        const auto fit=fit_phase_matrix_free_trust(problem,options);
        check(fit.accepted()&&fit.trust.stop==eonopt::TrustStop::stationary,"Large-row matrix-free fit");
        accounting(fit);
        check(fit.trust.accepted>0&&fit.trust.value<1e-12,"Trust objective reduction");
        check(fit.predictions.size()==100&&fit.weighted_residuals.size()==100,"Prediction receipt layout");
        const Vector truth{std::log(2.7/2.)/.8,std::log(3.4/3.)/1.2};
        for(std::size_t j=0;j<truth.size();++j){
            near(fit.trust.x[j],truth[j],2e-6,"Independent analytic recovery");
            max_coordinate_error=std::max(max_coordinate_error,std::abs(fit.trust.x[j]-truth[j]));
        }
        near(fit.predictions[0],20./6.1,2e-6,"Final pressure");
        near(fit.predictions[1],2.7*20./6.1,2e-6,"Final volume");
        const PhaseInverseProblem aggregate(base,20.,grid,vars,data);
        const auto direct=aggregate.evaluate(fit.trust.x);
        near(direct.objective(),fit.trust.value,2e-10,"Fresh final objective");
        for(std::size_t j=0;j<truth.size();++j)
            near(direct.gradient[j],fit.trust.gradient[j],2e-9,"Fresh final gradient");
        max_projected_gradient=std::max(max_projected_gradient,fit.independent_projected_gradient);
        max_evaluations=std::max(max_evaluations,fit.native_evaluations);
        max_actions=std::max(max_actions,fit.directional_actions);

        auto limits=options;limits.max_evaluations=1;
        const auto evaluation_stop=fit_phase_matrix_free_trust(problem,limits);
        accounting(evaluation_stop);
        check(!evaluation_stop.accepted()&&evaluation_stop.trust.stop==eonopt::TrustStop::evaluation_limit&&
              evaluation_stop.primal_trajectories==1&&evaluation_stop.directional_actions==0&&
              evaluation_stop.trust.x==Vector({0.,0.}),"Evaluation-limit snapshot");
        limits=options;limits.max_actions=1;
        const auto action_stop=fit_phase_matrix_free_trust(problem,limits);
        accounting(action_stop);
        check(!action_stop.accepted()&&action_stop.trust.stop==eonopt::TrustStop::action_limit&&
              action_stop.primal_trajectories==1&&action_stop.directional_actions==1&&
              action_stop.trust.x==Vector({0.,0.}),"Action-limit snapshot");

        // A deliberately oversized Newton step must be rejected. The
        // two-evaluation limit returns the initial accepted trajectory,
        // not the last trial's different model/prediction.
        auto wide=vars.front();wide.scale=1.;wide.lower=-4.;wide.upper=4.;wide.initial=-3.;
        const Objective pressure{"pressure",{{0,0,ObservableKind::pressure,0,5.,1.}}};
        const PhaseMatrixFreeInverseProblem rejection(base,20.,grid,{wide},pressure);
        limits=options;limits.initial_radius=5.;limits.max_evaluations=2;
        const auto rejected=fit_phase_matrix_free_trust(rejection,limits);
        accounting(rejected);
        check(rejected.trust.rejected==1&&rejected.trust.accepted==0&&
              rejected.trust.stop==eonopt::TrustStop::evaluation_limit&&
              rejected.trust.x==Vector({-3.}),"Rejected trial must not replace accepted cache");
        near(rejected.predictions[0],20./(2.*std::exp(-3.)+3.),2e-10,"Retained initial pressure");

        auto bounded=vars.front();bounded.upper=.1;
        const Objective bound_target{"bound",{{0,0,ObservableKind::pressure,0,20./6.,1.}}};
        const PhaseMatrixFreeInverseProblem bound(base,20.,grid,{bounded},bound_target);
        const auto active=fit_phase_matrix_free_trust(bound,options);
        accounting(active);
        check(active.accepted()&&active.trust.x[0]==bounded.upper&&
              active.trust.gradient[0]<-1e-4&&active.independent_projected_gradient==0.,"Active bound KKT");

        auto cap=data;cap.terms.resize(4096,data.terms.front());
        const PhaseMatrixFreeInverseProblem capped(base,20.,grid,vars,cap);
        limits=options;limits.max_evaluations=1;
        const auto capacity=fit_phase_matrix_free_trust(capped,limits);
        accounting(capacity);
        check(capacity.predictions.size()==4096&&capacity.primal_trajectories==1&&
              capacity.directional_actions==0&&capacity.transpose_actions==1&&
              capacity.trust.stop==eonopt::TrustStop::evaluation_limit,"4096-row objective capacity");
        cap.terms.push_back(cap.terms.front());
        reject([&]{(void)PhaseMatrixFreeInverseProblem(base,20.,grid,vars,cap);});
        auto invalid=data;invalid.terms.front().step=41;
        reject([&]{(void)PhaseMatrixFreeInverseProblem(base,20.,grid,vars,invalid);});
        limits=options;limits.max_actions=50001;
        reject([&]{(void)fit_phase_matrix_free_trust(problem,limits);});
    }
    std::cout.precision(17);
    std::cout<<"schemes=2 training_rows=100 capacity_rows=4096 max_coordinate_error="
             <<max_coordinate_error<<" max_projected_gradient="<<max_projected_gradient
             <<" max_primal_trajectories="<<max_evaluations<<" max_curvature_actions="<<max_actions
             <<" rejected_trial_retention=2 active_bound_kkt=2 budget_stops=4\n";
}
