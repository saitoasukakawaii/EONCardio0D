#include <eoncardio0d/experimental/phase_eonopt_trust.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio::phase;

namespace {
void check(bool condition,const char* message){
    if(!condition)throw std::runtime_error(message);
}
void near(double a,double b,double tolerance,const char* message){
    check(std::isfinite(a)&&std::isfinite(b)&&std::abs(a-b)<=tolerance,message);
}
template<class F>void rejects(F&& f){
    bool rejected=false;
    try{f();}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Expected invalid input rejection");
}
Network model(){
    Config c;
    c.nodes={"a","b"};
    c.branches={{"ab",0,1,2.,false}};
    c.phases={{"rest",1.,{{2.,0.},{3.,0.}},{true}}};
    return Network(c);
}
std::vector<InverseVariable> variables(){
    return {{{ParameterKind::relative_compliance,0,all_phases},.8,-.7,.7,0.,0.,0.},
            {{ParameterKind::relative_compliance,1,all_phases},1.2,-.7,.7,0.,0.,0.}};
}
Objective observations(){
    // Exact synthetic equilibrium for Ca=2.7, Cb=3.4.
    const double p=20./6.1;
    return {"training",{{0,0,ObservableKind::pressure,0,p,4.},
                         {0,40,ObservableKind::volume,0,2.7*p,.25},
                         {0,20,ObservableKind::pressure,1,p,.5}}};
}
void compare_action(const Network& base,const Grid& grid){
    auto vars=variables();
    vars[0].prior=-.1;vars[0].penalty=.3;
    vars[1].prior=.15;vars[1].penalty=.7;
    const auto data=observations();
    const PhaseGaussNewtonProblem gn(base,20.,grid,vars,data);
    const PhaseInverseProblem aggregate(base,20.,grid,vars,data);
    const Vector z{.2,-.1},direction{.6,-.4};
    const auto row=gn.evaluate(z);
    const auto ref=aggregate.evaluate(z);
    near(row.inverse.data_loss,ref.data_loss,2e-10,"Data objective equivalence");
    near(row.inverse.regularization_loss,ref.regularization_loss,1e-14,"Prior objective equivalence");
    for(std::size_t i=0;i<z.size();++i)
        near(row.inverse.gradient[i],ref.gradient[i],2e-9,"Row/aggregate adjoint gradient equivalence");

    // Independent closed-form observable derivatives, including scales.
    const double ca=2.*std::exp(.8*z[0]),cb=3.*std::exp(1.2*z[1]),p=20./(ca+cb);
    const double pa=-p*.8*ca/(ca+cb),pb=-p*1.2*cb/(ca+cb);
    const Matrix analytic{{2.*pa,2.*pb},
                          {.5*(.8*ca*p+ca*pa),.5*ca*pb},
                          {std::sqrt(.5)*pa,std::sqrt(.5)*pb}};
    Vector expected{.3*direction[0],.7*direction[1]};
    for(std::size_t i=0;i<analytic.size();++i){
        double inner=0.;
        for(std::size_t k=0;k<z.size();++k){
            near(row.weighted_jacobian[i][k],analytic[i][k],2e-10,"Analytic weighted Jacobian");
            inner+=analytic[i][k]*direction[k];
        }
        for(std::size_t k=0;k<z.size();++k)expected[k]+=analytic[i][k]*inner;
    }
    const auto action=phase_gauss_newton_action(row.weighted_jacobian,gn.penalty(),direction);
    for(std::size_t k=0;k<z.size();++k)near(action[k],expected[k],2e-9,"Analytic Gauss-Newton action");
    check(adjoint_detail::dot(direction,action)>0.,"Positive prior-augmented curvature");
}
} // namespace

int main(){
    double max_coordinate_error=0.,max_projected_gradient=0.;
    std::size_t max_evaluations=0,max_actions=0;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{40},scheme};
        const auto base=model();
        compare_action(base,grid);
        const auto vars=variables();
        const auto data=observations();
        const PhaseGaussNewtonProblem gn(base,20.,grid,vars,data);
        eonopt::TrustOptions options;
        options.gradient_tolerance=1e-7;
        options.cg_relative_tolerance=1e-10;
        const auto fit=fit_phase_eonopt_trust(gn,options);
        check(fit.accepted()&&fit.trust.stop==eonopt::TrustStop::stationary,"Trust fit failed");
        check(fit.native_evaluations==fit.trust.evaluations&&fit.curvature_actions==fit.trust.actions,
              "Exact callback accounting");
        check(fit.evaluation.data_rank.rank==2&&fit.evaluation.data_rank.nullity==0,"Data rank");
        check(fit.trust.accepted>0&&fit.trust.value<1e-12,"Trust reduction");
        check(fit.evaluation.inverse.gradient==fit.trust.gradient,"Returned gradient identity");
        check(fit.evaluation.inverse.objective()==fit.trust.value,"Returned value identity");
        const Vector truth{std::log(2.7/2.)/.8,std::log(3.4/3.)/1.2};
        for(std::size_t k=0;k<truth.size();++k){
            near(fit.trust.x[k],truth[k],2e-6,"Analytic trust recovery");
            max_coordinate_error=std::max(max_coordinate_error,std::abs(fit.trust.x[k]-truth[k]));
        }
        const PhaseInverseProblem aggregate(base,20.,grid,vars,data);
        const auto independent=aggregate.evaluate(fit.trust.x);
        near(independent.objective(),fit.trust.value,2e-10,"Independent returned objective");
        for(std::size_t k=0;k<truth.size();++k)
            near(independent.gradient[k],fit.trust.gradient[k],2e-9,"Independent returned gradient");
        max_projected_gradient=std::max(max_projected_gradient,fit.independent_projected_gradient);
        max_evaluations=std::max(max_evaluations,fit.native_evaluations);
        max_actions=std::max(max_actions,fit.curvature_actions);

        auto limited=options;
        limited.max_evaluations=1;
        const auto evaluation_stop=fit_phase_eonopt_trust(gn,limited);
        check(evaluation_stop.trust.stop==eonopt::TrustStop::evaluation_limit&&!evaluation_stop.accepted(),
              "Evaluation budget must not promote acceptance");
        check(evaluation_stop.native_evaluations==1&&evaluation_stop.curvature_actions==0&&
              evaluation_stop.trust.x==Vector({0.,0.}),"Initial snapshot after evaluation budget");
        limited=options;limited.max_actions=1;
        const auto action_stop=fit_phase_eonopt_trust(gn,limited);
        check(action_stop.trust.stop==eonopt::TrustStop::action_limit&&!action_stop.accepted(),
              "Action budget must not promote acceptance");
        check(action_stop.native_evaluations==1&&action_stop.curvature_actions==1&&
              action_stop.trust.x==Vector({0.,0.}),"Initial snapshot after action budget");

        auto bounded=vars.front();bounded.upper=.1;
        const Objective pressure{"pressure",{{0,0,ObservableKind::pressure,0,20./6.,1.}}};
        const PhaseGaussNewtonProblem bound(base,20.,grid,{bounded},pressure);
        const auto active=fit_phase_eonopt_trust(bound,options);
        check(active.accepted()&&active.trust.x[0]==bounded.upper,"Active upper bound");
        check(active.trust.gradient[0]<-1e-4&&active.independent_projected_gradient==0.,"Nonzero raw gradient at bound");

        auto regularized=vars;for(auto& v:regularized)v.penalty=1.;
        const Objective sparse{"sparse",{{0,0,ObservableKind::pressure,0,4.,1.}}};
        const PhaseGaussNewtonProblem deficient(base,20.,grid,regularized,sparse);
        const auto rank_one=fit_phase_eonopt_trust(deficient,options);
        check(rank_one.accepted()&&rank_one.evaluation.data_rank.rank==1&&
              rank_one.evaluation.data_rank.nullity==1,"Priors must not inflate data rank");
        auto too_many=data;too_many.terms.resize(17,data.terms.front());
        rejects([&]{(void)PhaseGaussNewtonProblem(base,20.,grid,vars,too_many);});
        limited=options;limited.max_evaluations=4097;
        rejects([&]{(void)fit_phase_eonopt_trust(gn,limited);});
    }
    rejects([]{(void)phase_gauss_newton_action({{1.,2.}},{1.},{1.});});
    rejects([]{(void)phase_gauss_newton_action({{1.}},{-1.},{1.});});
    std::cout.precision(17);
    std::cout<<"schemes=2 analytic_action_checks=2 full_rank=2 sparse_rank=1"
             <<" max_coordinate_error="<<max_coordinate_error
             <<" max_projected_gradient="<<max_projected_gradient
             <<" max_native_evaluations="<<max_evaluations<<" max_curvature_actions="<<max_actions
             <<" evaluation_budget_stops=2 action_budget_stops=2 active_bound_kkt=2\n";
}
