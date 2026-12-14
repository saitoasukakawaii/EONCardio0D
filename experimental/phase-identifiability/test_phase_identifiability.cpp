#include <eoncardio0d/experimental/phase_identifiability.hpp>
#include <iostream>
using namespace eon::cardio::phase;

void check(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
void near(double a,double b,double tolerance,const char* message){
    check(std::isfinite(a)&&std::isfinite(b)&&std::abs(a-b)<=tolerance*(1.+std::max(std::abs(a),std::abs(b))),message);
}
template<class F>void reject(F&& f){
    bool rejected=false;
    try{f();}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Expected invalid input rejection");
}
void test_rank(){
    const auto diagonal=sensitivity_rank({{3.,0.},{0.,1.}});
    check(diagonal.rank==2&&diagonal.nullity==0,"Diagonal rank");
    near(diagonal.full_column_condition,3.,1e-14,"Diagonal condition");
    const auto correlated=sensitivity_rank({{1.,1.},{0.,1.}});
    const double golden=(1.+std::sqrt(5.))/2.;
    near(correlated.singular_values[0],golden,1e-14,"Correlated largest singular value");
    near(correlated.singular_values[1],1./golden,1e-14,"Correlated smallest singular value");
    const auto duplicate=sensitivity_rank({{1.,1.},{1.,1.}});
    check(duplicate.rank==1&&duplicate.nullity==1&&std::isinf(duplicate.full_column_condition),"Duplicate columns");
    near(duplicate.singular_values[0],2.,1e-14,"Duplicate singular value");
    const auto wide=sensitivity_rank({{3.,4.,0.}});
    check(wide.rank==1&&wide.nullity==2&&std::isinf(wide.full_column_condition),"Underdetermined rank");
    near(wide.singular_values[0],5.,1e-14,"Wide singular value");
    const auto zero=sensitivity_rank({{0.,0.,0.},{0.,0.,0.}});
    check(zero.rank==0&&zero.nullity==3&&zero.singular_values==Vector(2),"Zero matrix");
    const Matrix small{{1.,0.},{0.,1e-10}};
    check(sensitivity_rank(small).rank==1,"Default rank cutoff");
    check(sensitivity_rank(small,{1e-12,0.}).rank==2,"Resolved small singular value");
    check(sensitivity_rank(small,{1e-12,1e-9}).rank==1,"Absolute rank cutoff");
    const auto large=sensitivity_rank({{1e200,1e200},{0.,1e200}});
    near(large.singular_values[0]/1e200,golden,1e-14,"SVD scaling");
    near(large.singular_values[1]/1e200,1./golden,1e-14,"SVD scaling small singular value");
    reject([]{(void)sensitivity_rank({{1.,2.},{3.}});});
    reject([]{(void)sensitivity_rank({{std::numeric_limits<double>::infinity()}});});
    reject([]{(void)sensitivity_rank({{1.}},{0.,0.});});
}
Config model(){
    return {{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
            {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
             {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
}
Vector measure(const Config& c,const Grid& grid,const std::vector<SensitivityObservation>& observations){
    Vector values(observations.size());
    std::vector<bool> seen(values.size(),false);
    std::size_t active=all_phases;
    unsigned step=0;
    const auto orbit=Network(c).periodic(20.,grid,[&](std::size_t k,double,const State& state){
        if(k!=active){active=k;step=0;}else ++step;
        for(std::size_t j=0;j<values.size();++j){
            const auto& o=observations[j];
            if(o.phase!=k||o.step!=step||o.kind==ObservableKind::transport)continue;
            switch(o.kind){
                case ObservableKind::volume:values[j]=state.v.at(o.index);break;
                case ObservableKind::pressure:values[j]=state.p.at(o.index);break;
                case ObservableKind::flow:values[j]=state.q.at(o.index);break;
                case ObservableKind::transport:break;
            }
            seen[j]=true;
        }
    });
    for(std::size_t j=0;j<values.size();++j){
        const auto& o=observations[j];
        if(o.kind==ObservableKind::transport){
            check(o.phase+1==grid.steps.size()&&o.step==grid.steps.back(),"Test transport is final-cycle only");
            values[j]=orbit.cycle.net_ml.at(o.index);seen[j]=true;
        }
        check(seen[j],"Missing independent primal sample");
    }
    return values;
}
// Independent transformation for the three test coordinates; do not use
// a production inverse helper or an adjoint observation for finite differences.
Config perturbed(std::size_t j,double z){
    auto c=model();
    if(j==0)c.branches[0].resistance*=std::exp(.8*z);
    else if(j==1)c.phases[1].storage[0].compliance*=std::exp(1.2*z);
    else if(j==2)c.phases[1].storage[0].reference_volume+=2.*z;
    else throw std::logic_error("Unexpected test parameter");
    return c;
}
int main(){
    test_rank();
    using K=ObservableKind;
    const std::vector<SensitivityCoordinate> coordinates{
        {{ParameterKind::relative_resistance,0,all_phases},.8},
        {{ParameterKind::relative_compliance,0,1},1.2},
        {{ParameterKind::reference_volume_ml,0,1},2.}};
    const std::vector<SensitivityObservation> observations{
        {0,60,K::pressure,0,4.},{1,0,K::pressure,0,.25},
        {1,40,K::pressure,0,1.},{1,20,K::flow,0,9.},
        {0,30,K::volume,1,1.},{1,40,K::transport,0,2.},
        {0,10,K::flow,0,1.},{1,20,K::volume,2,0.}};
    double max_fd=0.;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{60,40},scheme};
        const Network network(model());
        const auto fit=periodic_identifiability(network,20.,grid,coordinates,observations);
        const auto base=measure(model(),grid,observations);
        check(fit.rank.rank==3&&fit.rank.nullity==0&&std::isfinite(fit.rank.full_column_condition),"Full column rank fixture");
        for(std::size_t i=0;i<base.size();++i)near(fit.observations[i],base[i],1e-12,"Primal observation");
        for(std::size_t j=0;j<coordinates.size();++j){
            constexpr double eps=1e-5;
            const auto plus=measure(perturbed(j,eps),grid,observations);
            const auto minus=measure(perturbed(j,-eps),grid,observations);
            for(std::size_t i=0;i<observations.size();++i){
                const double fd=std::sqrt(observations[i].weight)*(plus[i]-minus[i])/(2.*eps);
                const double adj=fit.weighted_jacobian[i][j];
                near(adj,fd,2e-6,"Weighted scaled adjoint vs independent primal FD");
                max_fd=std::max(max_fd,std::abs(adj-fd));
            }
        }
        for(double x:fit.weighted_jacobian[6])check(x==0.,"Closed branch must have zero sensitivity");
        for(double x:fit.weighted_jacobian[7])check(x==0.,"Zero observation weight must give zero row");
        const auto unobservable=periodic_identifiability(network,20.,grid,coordinates,{{0,10,K::flow,0,1.}});
        check(unobservable.rank.rank==0&&unobservable.rank.nullity==3,"Closed branch rank zero");
        const auto repeated=periodic_identifiability(network,20.,grid,coordinates,
            {{1,0,K::pressure,0,1.},{1,0,K::pressure,0,4.}});
        check(repeated.rank.rank==1&&repeated.rank.nullity==2,"Repeated observation is not independent evidence");
        auto overlapping=coordinates;
        overlapping.push_back({{ParameterKind::relative_compliance,0,all_phases},1.});
        reject([&]{(void)periodic_identifiability(network,20.,grid,overlapping,observations);});
        auto bad=observations;bad[0].weight=-1.;
        reject([&]{(void)periodic_identifiability(network,20.,grid,coordinates,bad);});
        auto bad_scale=coordinates;bad_scale[0].scale=0.;
        reject([&]{(void)periodic_identifiability(network,20.,grid,bad_scale,observations);});
    }
    std::cout.precision(17);
    std::cout<<"schemes=2 weighted_gradient_checks=48 max_fd_error="<<max_fd
             <<" full_rank=3 repeated_rank=1 closed_branch_rank=0\n";
}
