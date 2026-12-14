#include <eoncardio0d/experimental/phase_observation_operator.hpp>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio::phase;

namespace {
void check(bool condition,const char* message){
    if(!condition)throw std::runtime_error(message);
}
void near(double a,double b,double tolerance,const char* message){
    check(std::isfinite(a)&&std::isfinite(b)&&
          std::abs(a-b)<=tolerance*(1.+std::max(std::abs(a),std::abs(b))),message);
}
template<class F>void reject(F&& f){
    bool rejected=false;
    try{f();}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"Expected invalid operator input rejection");
}
Config model(){
    return {{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
            {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
             {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
}
std::vector<SensitivityCoordinate> coordinates(){
    return {{{ParameterKind::relative_resistance,0,all_phases},.8},
            {{ParameterKind::relative_compliance,1,all_phases},.7},
            {{ParameterKind::relative_compliance,0,1},1.2},
            {{ParameterKind::reference_volume_ml,0,1},2.}};
}
std::vector<SensitivityObservation> observations(){
    using K=ObservableKind;
    std::vector<SensitivityObservation> rows;
    for(std::size_t k=0;k<2;++k)for(unsigned j:{0u,10u,20u,30u,40u}){
        for(const auto& o:std::vector<SensitivityObservation>{
            {k,j,K::volume,0,1.},{k,j,K::pressure,0,4.},
            {k,j,K::pressure,2,.25},{k,j,K::flow,0,9.},
            {k,j,K::flow,2,1.},{k,j,K::transport,0,2.},
            {k,j,K::transport,2,.5},{k,j,K::volume,1,1.},
            {k,j,K::flow,1,.75},{k,j,K::pressure,1,0.}})
            rows.push_back(o);
    }
    return rows;
}
Config perturb(const Vector& d,double eps){
    auto c=model();
    c.branches[0].resistance*=std::exp(.8*d[0]*eps);
    for(auto& p:c.phases)p.storage[1].compliance*=std::exp(.7*d[1]*eps);
    c.phases[1].storage[0].compliance*=std::exp(1.2*d[2]*eps);
    c.phases[1].storage[0].reference_volume+=2.*d[3]*eps;
    return c;
}
// Independent primal callback and native cycle ledger, including internal
// phase boundaries. Does not call the new operator's prediction method.
Vector measure(const Config& c,const Grid& grid,const std::vector<SensitivityObservation>& rows){
    Vector values(rows.size()),integral(c.branches.size()),previous;
    std::vector<bool> seen(rows.size(),false);
    std::size_t active=all_phases;unsigned step=0;
    const double th=grid.scheme==Scheme::backward_euler?1.:.5;
    const auto orbit=Network(c).periodic(20.,grid,[&](std::size_t k,double,const State& x){
        if(active!=k){active=k;step=0;}
        else{
            ++step;
            const double h=c.phases[k].duration_s/static_cast<double>(grid.steps[k]);
            for(std::size_t j=0;j<integral.size();++j)
                integral[j]+=h*((1.-th)*previous[j]+th*x.q[j]);
        }
        previous=x.q;
        for(std::size_t i=0;i<rows.size();++i){
            const auto& o=rows[i];
            if(o.phase!=k||o.step!=step)continue;
            switch(o.kind){
                case ObservableKind::volume:values[i]=x.v.at(o.index);break;
                case ObservableKind::pressure:values[i]=x.p.at(o.index);break;
                case ObservableKind::flow:values[i]=x.q.at(o.index);break;
                case ObservableKind::transport:values[i]=integral.at(o.index);break;
            }
            seen[i]=true;
        }
    });
    check(std::find(seen.begin(),seen.end(),false)==seen.end(),"Missing independent observation");
    for(std::size_t j=0;j<integral.size();++j)
        near(integral[j],orbit.cycle.net_ml[j],1e-12,"Independent transport ledger");
    return values;
}
Matrix explicit_rows(const Network& n,const Grid& grid,
                    const std::vector<SensitivityCoordinate>& params,
                    const std::vector<SensitivityObservation>& rows){
    Matrix result;
    for(std::size_t i=0;i<rows.size();i+=16){
        std::vector<SensitivityObservation> part;
        for(std::size_t j=i;j<std::min(i+16,rows.size());++j)part.push_back(rows[j]);
        auto block=periodic_identifiability(n,20.,grid,params,part);
        result.insert(result.end(),block.weighted_jacobian.begin(),block.weighted_jacobian.end());
    }
    return result;
}

void verify_cache(const PhaseObservationOperator& op,const Network& network,const Grid& grid,
                  const std::vector<SensitivityCoordinate>& coordinates){
    const auto& cache=op.cached_adjoint();
    check(cache.samples().size()==82,"Shared cache sample count");
    check(cache.samples()[40].time==cache.samples()[41].time,"One-sided sample time");
    check(cache.samples()[40].state.v==cache.samples()[41].state.v,"Scheduled volume continuity");
    const auto* original_storage=cache.samples().data();
    const auto initial_volume=cache.base().initial.v;
    const auto final_transport=cache.samples().back().transport;
    std::vector<Parameter> params;
    for(const auto& coordinate:coordinates)params.push_back(coordinate.parameter);
    const Objective mixed{"mixed",{
        {0,40,ObservableKind::pressure,0,2.,.8},
        {1,0,ObservableKind::pressure,0,3.,1.2},
        {1,40,ObservableKind::transport,0,.1,-.3,LossKind::linear},
        {1,30,ObservableKind::volume,2,4.,.5}}};
    const Objective alternate{"alternate",{
        {0,20,ObservableKind::flow,0,1.,.7},
        {1,30,ObservableKind::flow,1,0.,-.2,LossKind::linear},
        {0,40,ObservableKind::transport,2,0.,1.,LossKind::linear}}};
    const auto cached=cache.evaluate(params,{mixed,alternate});
    const auto direct=periodic_adjoint(network,20.,grid,params,{mixed,alternate});
    check(cached.size()==direct.objectives.size(),"Cached objective layout");
    for(std::size_t i=0;i<cached.size();++i){
        near(cached[i].value,direct.objectives[i].value,1e-12,"Cached objective");
        near(cached[i].adjoint_residual,direct.objectives[i].adjoint_residual,1e-12,"Cached closure");
        for(std::size_t j=0;j<params.size();++j)
            near(cached[i].gradient[j],direct.objectives[i].gradient[j],2e-12,"Cached vs fresh adjoint");
    }
    // Vary objective order and parameter subset on the same immutable orbit.
    const auto reordered=cache.evaluate(params,{alternate,mixed});
    check(reordered[0].gradient==cached[1].gradient&&reordered[1].gradient==cached[0].gradient,
          "Objective order must not leak covector state");
    const std::vector<Parameter> subset{params[3],params[0]};
    const auto reduced=cache.evaluate(subset,{mixed});
    near(reduced[0].gradient[0],cached[0].gradient[3],2e-12,"Parameter subset order");
    near(reduced[0].gradient[1],cached[0].gradient[0],2e-12,"Parameter subset order");
    auto bad=mixed;bad.terms.front().step=41;
    reject([&]{(void)cache.evaluate(params,{bad});});
    reject([&]{(void)cache.evaluate(params,{});});
    auto duplicate=params;duplicate.push_back(params.front());
    reject([&]{(void)cache.evaluate(duplicate,{mixed});});
    reject([&]{(void)cache.evaluate(params,{mixed,mixed});});
    const auto after=cache.evaluate(params,{mixed});
    check(after[0].gradient==cached[0].gradient,"Rejected request must not pollute reusable cache");
    check(cache.samples().data()==original_storage&&cache.base().initial.v==initial_volume&&
          cache.samples().back().transport==final_transport,"Cached orbit must remain unchanged");
    reject([&]{(void)CachedPeriodicAdjoint(network,0.,grid);});
    reject([&]{(void)CachedPeriodicAdjoint(network,20.,Grid{{0,40},grid.scheme});});
}

} // namespace

int main(){
    const auto rows=observations();
    const auto params=coordinates();
    const Network network(model());
    const Vector d{.3,-.4,.2,.65},e{-.7,.12,.35,-.1},penalty{.2,0.,.3,.7};
    Vector w(rows.size());
    for(std::size_t i=0;i<w.size();++i)w[i]=static_cast<double>(i%7)/3.-1.;
    double max_forward=0.,max_transpose=0.,max_fd=0.,max_duality=0.,max_gn=0.;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid grid{{40,40},scheme};
        const PhaseObservationOperator op(network,20.,grid,params,rows);
        verify_cache(op,network,grid,params);
        check(op.observation_count()==100&&op.parameter_count()==4,"Operator dimensions");
        const auto reference=measure(model(),grid,rows);
        for(std::size_t i=0;i<rows.size();++i)near(op.values()[i],reference[i],1e-12,"Primal prediction");
        const auto jac=explicit_rows(network,grid,params,rows);
        const auto forward=op.apply(d),transpose=op.apply_transpose(w);
        const auto ref_forward=detail::apply(jac,d);
        const auto ref_transpose=detail::apply(adjoint_detail::transpose(jac),w);
        const auto plus=measure(perturb(d,1e-5),grid,rows),minus=measure(perturb(d,-1e-5),grid,rows);
        for(std::size_t i=0;i<rows.size();++i){
            const double fd=std::sqrt(rows[i].weight)*(plus[i]-minus[i])/(2e-5);
            near(forward[i],ref_forward[i],2e-9,"Directional action vs explicit Jacobian");
            near(forward[i],fd,2e-6,"Directional action vs independent primal FD");
            max_forward=std::max(max_forward,std::abs(forward[i]-ref_forward[i]));
            max_fd=std::max(max_fd,std::abs(forward[i]-fd));
            if(rows[i].weight==0.)check(forward[i]==0.,"Zero weight row");
            if(rows[i].kind==ObservableKind::flow&&
               !network.config().phases[rows[i].phase].open[rows[i].index])
                check(forward[i]==0.,"Closed branch row");
        }
        for(std::size_t j=0;j<params.size();++j){
            near(transpose[j],ref_transpose[j],2e-9,"Aggregate transpose vs explicit Jacobian");
            max_transpose=std::max(max_transpose,std::abs(transpose[j]-ref_transpose[j]));
        }
        const double a=adjoint_detail::dot(forward,w),b=adjoint_detail::dot(d,transpose);
        near(a,b,2e-9,"Directional/adjoint dot identity");
        max_duality=std::max(max_duality,std::abs(a-b));
        const auto gn=op.gauss_newton(d,penalty),gn_e=op.gauss_newton(e,penalty);
        auto ref_gn=detail::apply(adjoint_detail::transpose(jac),ref_forward);
        for(std::size_t j=0;j<params.size();++j){
            ref_gn[j]+=penalty[j]*d[j];
            near(gn[j],ref_gn[j],2e-9,"Gauss-Newton action");
            max_gn=std::max(max_gn,std::abs(gn[j]-ref_gn[j]));
        }
        near(adjoint_detail::dot(e,gn),adjoint_detail::dot(d,gn_e),2e-9,"Symmetric curvature");
        const double energy=adjoint_detail::dot(d,gn);
        double expected=adjoint_detail::dot(forward,forward);
        for(std::size_t j=0;j<d.size();++j)expected+=penalty[j]*d[j]*d[j];
        check(energy>=0.,"Positive semidefinite curvature");
        near(energy,expected,2e-9,"Curvature energy identity");
        const auto zero=op.apply(Vector(params.size()));
        const auto zero_t=op.apply_transpose(Vector(rows.size()));
        for(double v:zero)near(v,0.,1e-12,"Zero direction");
        for(double v:zero_t)near(v,0.,1e-12,"Zero covector");
        reject([&]{(void)op.apply({1.});});
        reject([&]{(void)op.apply_transpose({1.});});
        reject([&]{(void)op.gauss_newton(d,{-1.,0.,0.,0.});});
        auto bad=rows;bad.front().step=41;
        reject([&]{(void)PhaseObservationOperator(network,20.,grid,params,bad);});
        bad=rows;bad.front().weight=-1.;
        reject([&]{(void)PhaseObservationOperator(network,20.,grid,params,bad);});
        bad.resize(4097,rows.front());
        reject([&]{(void)PhaseObservationOperator(network,20.,grid,params,bad);});
        auto duplicate=params;duplicate.push_back(params.front());
        reject([&]{(void)PhaseObservationOperator(network,20.,grid,duplicate,rows);});
        check(op.apply_transpose(w)==transpose,"Repeated transpose must not retain prior objective covectors");
        check(op.apply(d)==forward,"Alternating actions must preserve the tangent base");
    }
    std::cout.precision(17);
    std::cout<<"schemes=2 observations=100 parameters=4 cache_reuse=pass max_forward_error="<<max_forward
             <<" max_transpose_error="<<max_transpose<<" max_directional_fd_error="<<max_fd
             <<" max_duality_error="<<max_duality<<" max_gauss_newton_error="<<max_gn<<'\n';
}
