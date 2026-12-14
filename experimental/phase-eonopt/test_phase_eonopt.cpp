#include <eoncardio0d/experimental/phase_eonopt.hpp>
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
Network model(){
    Config c;
    c.nodes={"a","b"};
    c.branches={{"ab",0,1,2.,false}};
    c.phases={{"rest",1.,{{2.,0.},{3.,0.}},{true}}};
    return Network(c);
}
InverseVariable compliance(){
    return {{ParameterKind::relative_compliance,0,all_phases},1.,-.7,.7,0.,0.,0.};
}
} // namespace

int main(){
    double max_error=0.;
    std::size_t max_calls=0;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{40},scheme};
        const Objective data{"training",{{0,0,ObservableKind::pressure,0,20./6.,1.}}};
        const PhaseInverseProblem problem(model(),20.,grid,{compliance()},data);
        EonOptInverseOptions options;
        options.search.step_tolerance=1e-9;
        const auto result=fit_phase_eonopt(problem,options);
        check(result.accepted(),"EONOpt analytic fit must satisfy both criteria");
        check(result.search.stop==eonopt::StopReason::converged,"Pattern search mesh stop");
        near(result.search.parameters[0],std::log(1.5),2e-6,"Dimensionless coordinate");
        near(result.evaluation.config.phases[0].storage[0].compliance,3.,1e-5,"Physical compliance");
        near(result.evaluation.data_loss,0.,1e-12,"Analytic data loss");
        check(result.search.evaluations<=options.search.max_evaluations,"Budget exceeded");
        check(result.projected_gradient_inf<=options.stationarity_tolerance,"Stationarity");
        max_error=std::max(max_error,std::abs(result.search.parameters[0]-std::log(1.5)));
        max_calls=std::max(max_calls,result.search.evaluations);

        // Cross-check the separate existing native optimization path.
        const auto native=fit_phase_inverse(problem);
        check(native.status==InverseStatus::converged,"Native fit");
        near(native.coordinates[0],result.search.parameters[0],2e-6,"Native/EONOpt agreement");

        // Mesh termination is deliberately coarse, not a stationarity claim.
        auto coarse=options;
        coarse.search.initial_step=.5;
        coarse.search.step_tolerance=.3;
        const auto mesh=fit_phase_eonopt(problem,coarse);
        check(mesh.search.stop==eonopt::StopReason::converged,"Coarse mesh stop");
        check(!mesh.stationary&&!mesh.accepted(),"Do not promote coarse mesh convergence");

        // A one-evaluation budget returns the exact accepted starting point.
        auto budget=options;
        budget.search.max_evaluations=1;
        const auto stopped=fit_phase_eonopt(problem,budget);
        check(stopped.search.stop==eonopt::StopReason::evaluation_limit,"Budget stop");
        check(stopped.search.evaluations==1&&!stopped.accepted(),"Budget cannot become success");
        near(stopped.search.parameters[0],0.,1e-15,"Retained start");
        near(stopped.evaluation.config.phases[0].storage[0].compliance,2.,1e-12,"Retained model");

        // Constrained optimum: the true compliance is above the upper bound.
        auto bounded=compliance();
        bounded.upper=.1;
        const PhaseInverseProblem active(model(),20.,grid,{bounded},data);
        const auto boundary=fit_phase_eonopt(active,options);
        check(boundary.accepted()&&boundary.stationary,"Boundary KKT");
        check(boundary.search.parameters[0]==bounded.upper,"Active upper bound");
        check(boundary.evaluation.gradient[0]<-1e-4,"Active nonzero raw gradient");

        auto invalid=options;
        invalid.search.max_evaluations=4097;
        bool rejected=false;
        try{(void)fit_phase_eonopt(problem,invalid);}
        catch(const std::invalid_argument&){rejected=true;}
        check(rejected,"Invalid budget must be rejected");
    }
    std::cout.precision(17);
    std::cout<<"schemes=2 max_coordinate_error="<<max_error<<" max_search_evaluations="<<max_calls
             <<" coarse_mesh_rejected=2 budget_stops=2 active_bound_kkt=2\n";
}
