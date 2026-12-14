#include <eoncardio0d/experimental/native_shooting.hpp>
#include <iomanip>
#include <iostream>

using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace {
void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
void near(double a,double b,double tol,const char* msg){
    if(!std::isfinite(a)||!std::isfinite(b)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<msg<<": "<<a<<" vs "<<b<<" tol "<<tol<<'\n';
        throw std::runtime_error(msg);
    }
}
const std::vector<NativeRequest> grid{{.1,NativeRequestKind::smooth,"",""},
    {.2,NativeRequestKind::smooth,"",""},{.35,NativeRequestKind::smooth,"",""},
    {.5,NativeRequestKind::smooth,"",""},{.7,NativeRequestKind::smooth,"",""},
    {1.,NativeRequestKind::smooth,"",""}};
Vector independent(double resistance,double pa){
    // Affine scalar BE recurrence for the specified periodic cosine chamber.
    double a=1.,b=0.,last=0.;
    const double pi=std::acos(-1.);
    for(const auto& r:grid){
        const double t=r.end==1.?0.:r.end;
        double activation=0.;
        if(t<.2)activation=.5*(1-std::cos(pi*t/.2));
        else if(t<.5)activation=.5*(1+std::cos(pi*(t-.2)/.3));
        const double h=r.end-last,elastance=.5+.5*activation;
        const double den=1+h*elastance*(1/resistance+1./3.);
        a/=den;b=(b+h*pa/resistance)/den;last=r.end;
    }
    return {b/(1-a),a};
}
void forced_rc(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: A, P: 10}
 - {type: Chamber, name: H, activation: cosine, Ep: 0.5, Ea: 0.5, Vinit: 4, start: 0, rise: 0.2, fall: 0.3}
 - {type: Pressure, name: B, P: 0}
 - {type: R, name: inlet, from: A, to: H, R: 2}
 - {type: R, name: outlet, from: H, to: B, R: 3}
)YAML");
    HybridNetwork net(cfg);
    const auto seed=net.initial();
    const auto v=net.dof("V_H"),p=net.dof("P_H"),q=net.dof("Q_inlet");
    const auto ledger=net.dof("external_net_ml"),n=net.names().size();
    Matrix basis(n,Vector(1)),left(1,Vector(n));basis[v][0]=1.;left[0][v]=1.;
    const std::vector<BEParameter> parameters{
        {BEParameterKind::resistance,"inlet"},{BEParameterKind::prescribed_pressure,"A"}};
    const auto r=native_periodic_shooting(cfg,seed,grid,basis,left,parameters);
    const auto ref=independent(2.,10.);
    near(r.trajectory.initial.value.x[v],ref[0],1e-8,"Independent periodic volume");
    near(r.trajectory.final.value.x[v],ref[0],1e-8,"Periodic endpoint");
    near(r.period_map.monodromy[0][0],ref[1],1e-10,"Independent monodromy");
    near(r.trajectory.net_ml[0]-r.trajectory.net_ml[1],0.,1e-8,"Periodic signed volume balance");
    near(r.initial_parameter[ledger][0],0.,1e-12,"Fixed initial exchange ledger");
    require(r.iterations>0&&r.iterations<=3&&r.residual_history.size()==r.iterations+1,
        "Shooting did not use checked correction");
    require(r.residual_history.back()<1e-9&&r.residual_history.front()>.1,
        "Expected nontrivial periodic closure");
    double max_difference=0.;
    for(std::size_t j=0;j<2;++j)for(double eps:{1e-4,5e-5}){
        double a=2.,b=10.;
        if(j==0)a-=eps;else b-=eps;
        const auto lo=independent(a,b);
        a=2.;b=10.;if(j==0)a+=eps;else b+=eps;
        const auto hi=independent(a,b);
        const double dv=(hi[0]-lo[0])/(2*eps),dp=.5*dv;
        near(r.reduced_parameter[0][j],dv,1e-7,"Periodic fixed-point parameter derivative");
        near(r.initial_parameter[v][j],dv,1e-7,"Full volume derivative");
        near(r.initial_parameter[p][j],dp,1e-7,"Consistent pressure derivative");
        const double dq=((j==1?1.:0.)-dp)/2.-(j==0?(10.-.5*ref[0])/4.:0.);
        near(r.initial_parameter[q][j],dq,1e-7,"Consistent inlet flow derivative");
        max_difference=std::max(max_difference,std::abs(dv-r.reduced_parameter[0][j]));
    }
    double excursion=0.;
    for(const auto& step:r.trajectory.steps)
        excursion=std::max(excursion,std::abs(step.accepted.state.value.x[v]-ref[0]));
    require(excursion>.01,"Nonstationary periodic forcing was not exercised");
    std::cout<<std::setprecision(17)<<"EON_SHOOTING volume "<<ref[0]<<" multiplier "<<ref[1]
        <<" closure "<<r.period_map.closure_error<<" iterations "<<r.iterations
        <<" max_parameter_error "<<max_difference<<'\n';
    bool rejected=false;auto bad=grid;bad.back().end=.99;
    try{(void)native_periodic_shooting(cfg,seed,bad,basis,left);}
    catch(const std::invalid_argument&){rejected=true;}
    require(rejected,"Accepted incomplete beat");
    rejected=false;auto invalid=basis;invalid[ledger][0]=1.;
    try{(void)native_periodic_shooting(cfg,seed,grid,invalid,left);}
    catch(const std::invalid_argument&){rejected=true;}
    require(rejected,"Accepted exchange ledger as phase variable");
}
void closed_inventory(){
    const auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: C, name: A, C: 2, Vinit: 9}
 - {type: C, name: B, C: 3, Vinit: 1}
 - {type: R, name: transfer, from: A, to: B, R: 2}
)YAML");
    HybridNetwork net(cfg);const auto seed=net.initial();
    const auto a=net.dof("V_A"),b=net.dof("V_B"),n=net.names().size();
    Matrix basis(n,Vector(1)),left(1,Vector(n));
    basis[a][0]=1.;basis[b][0]=-1.;left[0][a]=.5;left[0][b]=-.5;
    const auto r=native_periodic_shooting(cfg,seed,grid,basis,left);
    near(r.trajectory.initial.value.x[a],4.,1e-8,"Fixed-inventory volume A");
    near(r.trajectory.initial.value.x[b],6.,1e-8,"Fixed-inventory volume B");
    near(net.inventory(r.trajectory.final),10.,1e-8,"Preserved physical inventory");
    bool rejected=false;auto bad=basis;bad[b][0]=0.;
    try{(void)native_periodic_shooting(cfg,seed,grid,bad,left);}
    catch(const std::invalid_argument&){rejected=true;}
    require(rejected,"Accepted chart without valid left inverse");
    rejected=false;Matrix wrong(n,Vector(1)),wrong_left(1,Vector(n));
    wrong[a][0]=1.;wrong_left[0][a]=1.;
    try{(void)native_periodic_shooting(cfg,seed,grid,wrong,wrong_left);}
    catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted chart omitting varying physical inventory coordinate");
    rejected=false;Matrix full(n,Vector(2)),full_left(2,Vector(n));
    full[a][0]=1.;full[b][1]=1.;full_left[0][a]=1.;full_left[1][b]=1.;
    try{(void)native_periodic_shooting(cfg,seed,grid,full,full_left);}
    catch(const SolveFailure&){rejected=true;}
    require(rejected,"Accepted neutral total-inventory direction");
}
}
int main(){forced_rc();closed_inventory();}
