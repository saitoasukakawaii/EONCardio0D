#include <eoncardio0d/experimental/phase_inverse.hpp>
#include <iostream>
using namespace eon::cardio::phase;

void check(bool yes,const char* message){if(!yes)throw std::runtime_error(message);}
void near(double a,double b,double tolerance,const char* message){
    check(std::isfinite(a)&&std::isfinite(b)&&std::abs(a-b)<=tolerance*(1.+std::max(std::abs(a),std::abs(b))),message);
}
template<class F>void reject(F&& f){
    bool rejected=false;try{f();}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Expected invalid input rejection");
}
Config model(){
    return {{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
        {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
         {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
}
std::vector<InverseVariable> variables(){
    return {{{ParameterKind::relative_resistance,0,all_phases},.8,-.7,.7,0.,0.,0.},
            {{ParameterKind::relative_resistance,1,all_phases},.9,-.7,.7,0.,0.,0.},
            {{ParameterKind::relative_compliance,0,1},1.2,-.7,.7,0.,0.,0.}};
}
// The target is assembled from the primal callback and native cycle ledger,
// not from the inverse coordinate map or its objective/gradient evaluator.
Vector measure(const Config& c,const Grid& grid,const Objective& observations){
    Vector values(observations.terms.size());
    std::vector<bool> seen(values.size(),false);
    std::size_t active=all_phases;unsigned step=0;
    const auto orbit=Network(c).periodic(20.,grid,[&](std::size_t k,double,const State& x){
        if(k!=active){step=0;active=k;}else ++step;
        for(std::size_t j=0;j<values.size();++j){
            const auto& t=observations.terms[j];
            if(k!=t.phase||step!=t.step||t.kind==ObservableKind::transport)continue;
            switch(t.kind){
                case ObservableKind::volume:values[j]=x.v.at(t.index);break;
                case ObservableKind::pressure:values[j]=x.p.at(t.index);break;
                case ObservableKind::flow:values[j]=x.q.at(t.index);break;
                case ObservableKind::transport:break;
            }
            seen[j]=true;
        }
    });
    for(std::size_t j=0;j<values.size();++j){
        const auto& t=observations.terms[j];
        if(t.kind==ObservableKind::transport){
            check(t.phase+1==grid.steps.size()&&t.step==grid.steps.back(),"Test transport is final-cycle only");
            values[j]=orbit.cycle.net_ml.at(t.index);seen[j]=true;
        }
        check(seen[j],"Missing target sample");
    }
    return values;
}
Objective observations(){
    using K=ObservableKind;
    return {"training",{
        {0,0,K::volume,0,0.,1.},{0,0,K::pressure,2,0.,1.},{0,0,K::flow,1,0.,1.},
        {0,30,K::pressure,1,0.,1.},{0,30,K::flow,2,0.,1.},{0,30,K::flow,1,0.,1.},
        {1,0,K::pressure,0,0.,1.},{1,0,K::volume,1,0.,1.},{1,0,K::flow,1,0.,1.},
        {1,40,K::pressure,0,0.,1.},{1,40,K::flow,0,0.,1.},{1,40,K::flow,1,0.,1.},
        {1,40,K::transport,0,0.,1.},{1,40,K::transport,1,0.,1.}}};
}
int main(){
    double max_gradient_error=0.,max_parameter_error=0.,max_heldout_error=0.;
    unsigned max_iterations=0,max_evaluations=0;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{60,40},scheme};const Vector truth{.12,-.16,.25};
        auto target=model();
        target.branches[0].resistance=2.*std::exp(.8*truth[0]);
        target.branches[1].resistance=3.*std::exp(.9*truth[1]);
        target.phases[1].storage[0].compliance=std::exp(1.2*truth[2]);
        auto data=observations();
        const auto y=measure(target,grid,data);
        for(std::size_t j=0;j<y.size();++j)data.terms[j].target=y[j];
        const PhaseInverseProblem problem(Network(model()),20.,grid,variables(),data);
        const auto result=fit_phase_inverse(problem);
        check(result.status==InverseStatus::converged,"Three-parameter recovery did not converge");
        check(result.projected_gradient_inf<=1e-8&&result.evaluation.data_loss<1e-11,"Recovery objective/KKT failure");
        check(result.evaluation.regularization_loss==0.,"Unexpected regularization");
        check(result.objective_history.size()==static_cast<std::size_t>(result.iterations)+1,"History size");
        for(std::size_t j=1;j<result.objective_history.size();++j)
            check(result.objective_history[j]<result.objective_history[j-1],"Accepted objective was not monotone");
        for(std::size_t j=0;j<truth.size();++j){
            near(result.coordinates[j],truth[j],2e-5,"Three-parameter recovery error");
            max_parameter_error=std::max(max_parameter_error,std::abs(result.coordinates[j]-truth[j]));
        }
        const Objective held{"holdout",{{1,20,ObservableKind::pressure,2,0.,1.}}};
        const double held_error=std::abs(measure(result.evaluation.config,grid,held)[0]-measure(target,grid,held)[0]);
        check(held_error<2e-5,"Held-out pressure error");
        max_heldout_error=std::max(max_heldout_error,held_error);
        max_iterations=std::max(max_iterations,result.iterations);
        max_evaluations=std::max(max_evaluations,result.evaluations);

        // Four-coordinate scaled derivative check includes additive Vref,
        // nonzero regularization, and a phase-local compliance coordinate.
        auto scaled=variables();
        scaled[0].penalty=.13;scaled[0].prior=-.2;
        scaled.push_back({{ParameterKind::reference_volume_ml,0,1},2.,-.7,.7,0.,.15,.21});
        const PhaseInverseProblem regularized(Network(model()),20.,grid,scaled,data);
        const Vector z{.03,-.07,.11,.06};
        const auto evaluation=regularized.evaluate(z);
        near(evaluation.regularization_loss,.5*.13*.23*.23+.5*.21*.09*.09,1e-13,"Regularization accounting");
        for(std::size_t j=0;j<z.size();++j){
            auto plus=z,minus=z;constexpr double eps=1e-5;plus[j]+=eps;minus[j]-=eps;
            const double fd=(regularized.evaluate(plus).objective()-regularized.evaluate(minus).objective())/(2.*eps);
            near(evaluation.gradient[j],fd,2e-6,"Scaled regularized adjoint vs central FD");
            max_gradient_error=std::max(max_gradient_error,std::abs(evaluation.gradient[j]-fd));
        }

        InverseOptions short_budget;short_budget.max_evaluations=1;
        const auto limited=fit_phase_inverse(problem,short_budget);
        check(limited.status==InverseStatus::evaluation_limit&&limited.evaluations==1&&limited.iterations==0,
              "Evaluation budget did not preserve best feasible iterate");

        auto one=variables();one.resize(1);one[0].upper=.2;one[0].prior=2.;one[0].penalty=1.;
        const Objective closed{"closed",{{0,10,ObservableKind::flow,0,0.,1.}}};
        const PhaseInverseProblem bounded(Network(model()),20.,grid,one,closed);
        const auto at_bound=fit_phase_inverse(bounded);
        check(at_bound.status==InverseStatus::converged&&at_bound.coordinates[0]==.2&&
              at_bound.projected_gradient_inf==0.&&at_bound.evaluation.gradient[0]<-1.,
              "Active bound must converge despite nonzero raw gradient");

        auto overlap=variables();
        overlap.push_back({{ParameterKind::relative_compliance,0,all_phases},1.,-.7,.7,0.,0.,0.});
        reject([&]{(void)PhaseInverseProblem(Network(model()),20.,grid,overlap,data);});
        auto bad=variables();bad[0].initial=2.;
        reject([&]{(void)PhaseInverseProblem(Network(model()),20.,grid,bad,data);});
        bad=variables();bad[0].scale=-1.;
        reject([&]{(void)PhaseInverseProblem(Network(model()),20.,grid,bad,data);});
        reject([&]{(void)problem.evaluate(Vector{2.,0.,0.});});
        auto linear=data;linear.terms[0].loss=LossKind::linear;
        reject([&]{(void)PhaseInverseProblem(Network(model()),20.,grid,variables(),linear);});
        auto zero=data;for(auto& term:zero.terms)term.weight=0.;
        reject([&]{(void)PhaseInverseProblem(Network(model()),20.,grid,variables(),zero);});
    }
    std::cout.precision(17);
    std::cout<<"schemes=2 recovery_parameters=3 scaled_gradient_checks=8 max_gradient_error="<<max_gradient_error
             <<" max_coordinate_error="<<max_parameter_error<<" max_heldout_error="<<max_heldout_error
             <<" max_iterations="<<max_iterations<<" max_evaluations="<<max_evaluations<<'\n';
}
