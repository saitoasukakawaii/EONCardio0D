#include <eoncardio0d/experimental/phase_inverse_diagnostics.hpp>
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
Network equilibrium(){
    Config c;
    c.nodes={"a","b"};
    c.branches={{"ab",0,1,2.,false}};
    c.phases={{"rest",1.,{{2.,0.},{3.,0.}},{true}}};
    return Network(c);
}
std::vector<InverseVariable> variables(){
    return {{{ParameterKind::relative_compliance,0,all_phases},1.,-.7,.7,0.,0.,0.},
            {{ParameterKind::relative_compliance,1,all_phases},1.,-.7,.7,0.,0.,0.}};
}
Objective noisy_training(){
    Objective o{"noisy_training",{}};
    // Seventeen measurements of one pressure, with fixed symmetric noise.
    // A distinct volume in the second adjoint batch adds independent rank.
    for(unsigned i=0;i<17;++i){
        const double p=i==16?3.4:(i%2==0?3.35:3.45);
        o.terms.push_back({0,i,ObservableKind::pressure,0,p,1./17.});
    }
    o.terms.push_back({0,40,ObservableKind::volume,0,9.6,1.});
    o.terms.push_back({0,20,ObservableKind::flow,0,123.,0.});
    return o;
}
template<class F>void rejected(F&& f,const char* message){
    try{f();}catch(const std::invalid_argument&){return;}
    throw std::runtime_error(message);
}
} // namespace

int main(){
    double max_coordinate_error=0.,max_loss_error=0.;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{40},scheme};
        const auto base=equilibrium();
        const auto v=variables();
        const auto data=noisy_training();
        const std::vector<ObjectiveTerm> holdout{
            {0,40,ObservableKind::volume,1,0.,5.},
            {0,20,ObservableKind::transport,0,0.,1.}};
        InverseOptions options;
        options.gradient_tolerance=1e-6;
        const auto result=fit_phase_inverse_diagnostics(base,20.,grid,v,data,holdout,options);
        check(result.fit.status==InverseStatus::converged,"Noisy analytic fit did not converge");
        check(result.initial_data.rank.rank==2&&result.final_data.rank.rank==2,"Combined observations must have full rank");
        check(result.final_data.rank.nullity==0&&std::isfinite(result.final_data.rank.full_column_condition),"Full-column conditioning");
        check(result.final_data.weighted_jacobian.size()==19,"All batches must be included in rank");
        check(result.final_data.weighted_jacobian.back()==Vector({0.,0.}),"Zero-weight row must remain zero");
        const Vector expected{std::log((9.6/3.4)/2.),std::log((10.4/3.4)/3.)};
        for(std::size_t i=0;i<expected.size();++i){
            const double err=std::abs(result.fit.coordinates[i]-expected[i]);
            max_coordinate_error=std::max(max_coordinate_error,err);
            near(result.fit.coordinates[i],expected[i],2e-5,"Analytic noisy optimum");
        }
        const double expected_loss=.5*(16./17.)*.05*.05;
        max_loss_error=std::max(max_loss_error,std::abs(result.fit.evaluation.data_loss-expected_loss));
        near(result.fit.evaluation.data_loss,expected_loss,1e-9,"Irreducible noise residual");
        near(result.holdout_predictions[0],10.4,2e-5,"Independent volume prediction");
        near(result.holdout_predictions[1],0.,1e-9,"Signed transport at equilibrium");
        near(result.holdout_loss,.5*5.*10.4*10.4,2e-3,"Holdout must be reported but excluded from optimization");
        check(result.training_residuals.size()==data.terms.size(),"Training residual size");
        check(result.holdout_residuals.size()==holdout.size(),"Holdout residual size");
        check(result.fit.evaluation.regularization_loss==0.,"Unexpected regularization");

        // Perfect regularized objective and KKT convergence do not make
        // two parameters identifiable from one pressure measurement.
        auto prior=v;
        for(auto& p:prior)p.penalty=1.;
        const Objective sparse{"sparse",{{0,0,ObservableKind::pressure,0,4.,1.}}};
        const auto deficient=fit_phase_inverse_diagnostics(base,20.,grid,prior,sparse,holdout);
        check(deficient.fit.status==InverseStatus::converged,"Sparse regularized fit must converge");
        check(deficient.initial_data.rank.rank==1&&deficient.final_data.rank.rank==1,"Prior must not inflate data rank");
        check(deficient.final_data.rank.nullity==1&&std::isinf(deficient.final_data.rank.full_column_condition),
              "Rank deficiency must be explicit");
        near(deficient.holdout_predictions[0],12.,1e-9,"Sparse fit preserves base configuration");

        options.max_evaluations=1;
        const auto stopped=fit_phase_inverse_diagnostics(base,20.,grid,v,data,holdout,options);
        check(stopped.fit.status==InverseStatus::evaluation_limit,"Nonconverged status must survive diagnostics");
        check(stopped.fit.evaluations==1&&stopped.fit.coordinates==Vector({0.,0.}),"Last feasible iterate");
        check(stopped.final_data.rank.rank==2,"Rank is separate from optimization convergence");

        auto invalid=data;
        invalid.terms.resize(65,data.terms.front());
        rejected([&]{(void)fit_phase_inverse_diagnostics(base,20.,grid,v,invalid);},"Observation cap");
        auto invalid_holdout=holdout;
        invalid_holdout.front().weight=-1.;
        rejected([&]{(void)fit_phase_inverse_diagnostics(base,20.,grid,v,data,invalid_holdout);},"Invalid holdout weight");
    }
    std::cout<<"schemes=2 training_rows=19 noisy_full_rank=2 sparse_rank=1"
             <<" max_coordinate_error="<<max_coordinate_error
             <<" max_irreducible_loss_error="<<max_loss_error<<'\n';
}
