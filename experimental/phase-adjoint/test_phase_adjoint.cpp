#include <eoncardio0d/experimental/phase_adjoint.hpp>
#include <iostream>
using namespace eon::cardio::phase;
void check(bool x,const char* m){if(!x)throw std::runtime_error(m);}
void near(double x,double y,double tol,const char* m){
    check(std::isfinite(x)&&std::isfinite(y)&&std::abs(x-y)<=tol*(1.+std::max(std::abs(x),std::abs(y))),m);
}
template<class F>void reject(F&& f){bool caught=false;try{f();}catch(const std::exception&){caught=true;}check(caught,"Expected invalid problem rejection");}
Config model(){
    return {{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
      {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
       {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
}
Config perturb(Config c,Parameter p,double e){
    if(p.kind==ParameterKind::relative_resistance)c.branches[p.index].resistance*=1.+e;
    else for(std::size_t k=0;k<c.phases.size();++k){
        if(p.phase_index!=all_phases&&p.phase_index!=k)continue;
        auto& s=c.phases[k].storage[p.index];
        if(p.kind==ParameterKind::relative_compliance)s.compliance*=1.+e;
        else s.reference_volume+=e;
    }
    return c;
}
struct Row { std::size_t phase;unsigned step;State x;Vector integral; };
std::vector<Row> trajectory(const Config& c,const Grid& g){
    std::vector<Row> rows;Vector integral(c.branches.size());
    const double th=g.scheme==Scheme::backward_euler?1.:.5;
    Network(c).periodic(20.,g,[&](std::size_t k,double,const State& x){
        unsigned j=0;
        if(!rows.empty()&&k==rows.back().phase){
            j=rows.back().step+1;const double dt=c.phases[k].duration_s/static_cast<double>(g.steps[k]);
            for(std::size_t i=0;i<integral.size();++i)integral[i]+=dt*((1.-th)*rows.back().x.q[i]+th*x.q[i]);
        }
        rows.push_back({k,j,x,integral});
    });
    return rows;
}
double value(const Row& row,const ObjectiveTerm& t){
    if(t.kind==ObservableKind::volume)return row.x.v[t.index];
    if(t.kind==ObservableKind::pressure)return row.x.p[t.index];
    if(t.kind==ObservableKind::flow)return row.x.q[t.index];
    return row.integral[t.index];
}
double objective_value(const Config& c,const Grid& g,const Objective& o){
    const auto rows=trajectory(c,g);double result=0.;
    for(const auto& t:o.terms){
        const auto i=std::find_if(rows.begin(),rows.end(),[&](const Row& r){return r.phase==t.phase&&r.step==t.step;});
        check(i!=rows.end(),"Missing objective sample");
        const double delta=value(*i,t)-t.target;
        result+=t.loss==LossKind::linear?t.weight*delta:.5*t.weight*delta*delta;
    }
    return result;
}
double tangent_value(const Config& c,const Grid& g,Parameter p,const Objective& o){
    const auto rows=trajectory(c,g);
    double result=0.;std::size_t i=0;
    periodic_observable_tangent(Network(c),20.,g,p,[&](std::size_t k,double,const State&,const ObservableTangent& d){
        const auto& row=rows.at(i++);check(row.phase==k,"Tangent reference phase");
        for(const auto& t:o.terms){
            if(t.phase!=k||t.step!=row.step)continue;
            double z=0.;
            if(t.kind==ObservableKind::volume)z=d.v[t.index];
            else if(t.kind==ObservableKind::pressure)z=d.p[t.index];
            else if(t.kind==ObservableKind::flow)z=d.q[t.index];
            else z=d.net_ml[t.index];
            result+=t.weight*(t.loss==LossKind::linear?1.:value(row,t)-t.target)*z;
        }
    });
    return result;
}
int main(){
    const auto c=model();
    const std::vector<Parameter> params={
        {ParameterKind::relative_resistance,0,all_phases},{ParameterKind::relative_resistance,1,all_phases},
        {ParameterKind::relative_compliance,0,1},{ParameterKind::relative_compliance,1,all_phases},
        {ParameterKind::reference_volume_ml,0,1},{ParameterKind::reference_volume_ml,2,all_phases}};
    const std::vector<Objective> objectives={
        {"one-sided pressure",{{0,40,ObservableKind::pressure,0,2.,1.2},{1,0,ObservableKind::pressure,0,3.,.7}}},
        {"mixed",{{0,0,ObservableKind::volume,0,5.,.4},{1,30,ObservableKind::volume,2,4.,.1},
            {0,12,ObservableKind::flow,2,.2,1.3},{1,17,ObservableKind::flow,0,.1,2.},
            {0,40,ObservableKind::transport,2,.2,.8},{1,0,ObservableKind::transport,2,.3,.6},
            {1,30,ObservableKind::transport,0,.1,1.2}}},
        {"signed linear",{{0,0,ObservableKind::pressure,1,0.,-.3,LossKind::linear},
            {1,30,ObservableKind::transport,1,0.,2.,LossKind::linear}}},
        {"closed branch",{{0,10,ObservableKind::flow,0,1.,1.}}},
        {"constant inventory",{{0,0,ObservableKind::volume,0,0.,1.,LossKind::linear},
            {0,0,ObservableKind::volume,1,0.,1.,LossKind::linear},{0,0,ObservableKind::volume,2,0.,1.,LossKind::linear}}}};
    double fd_error=0.,tangent_error=0.,closure=0.;
    for(const auto scheme:{Scheme::backward_euler,Scheme::trapezoidal}){
        const Grid g{{40,30},scheme};const auto out=periodic_adjoint(Network(c),20.,g,params,objectives);
        check(out.sample_count==72&&out.objectives.size()==objectives.size(),"Adjoint layout");
        for(std::size_t i=0;i<objectives.size();++i){
            const auto& a=out.objectives[i];const auto& o=objectives[i];
            near(a.value,objective_value(c,g,o),1e-12,"Objective value");
            closure=std::max(closure,a.adjoint_residual);
            for(std::size_t j=0;j<params.size();++j){
                constexpr double eps=1e-5;
                const auto plus=perturb(c,params[j],eps),minus=perturb(c,params[j],-eps);
                const double fd=(objective_value(plus,g,o)-objective_value(minus,g,o))/(2.*eps);
                const double fw=tangent_value(c,g,params[j],o);
                near(a.gradient[j],fd,2e-7,"Independent FD gradient");
                near(a.gradient[j],fw,2e-10,"Forward/adjoint duality");
                fd_error=std::max(fd_error,std::abs(a.gradient[j]-fd));
                tangent_error=std::max(tangent_error,std::abs(a.gradient[j]-fw));
                if(i>=3)near(a.gradient[j],0.,1e-9,"Closed or constant-inventory objective");
            }
        }
        auto bad=objectives;bad[0].terms[0].step=41;
        reject([&]{periodic_adjoint(Network(c),20.,g,params,bad);});
        bad=objectives;bad[0].terms[0].weight=-1.;
        reject([&]{periodic_adjoint(Network(c),20.,g,params,bad);});
        auto invalid=params;invalid.push_back(invalid.front());
        reject([&]{periodic_adjoint(Network(c),20.,g,invalid,objectives);});
    }
    std::cout.precision(17);
    std::cout<<"gradient_checks=60 max_fd_error="<<fd_error<<" max_forward_error="<<tangent_error<<" max_adjoint_residual="<<closure<<'\n';
}
