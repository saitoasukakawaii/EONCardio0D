#include <eoncardio0d/experimental/hybrid_time.hpp>
#include <iostream>
#include <iomanip>
#include <stdexcept>
using namespace eon::cardio;
using namespace eon::cardio::experimental;

void near(double a,double b,double tol,const char* tag){
    if(!std::isfinite(a)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<tag<<": "<<a<<" vs "<<b<<" limit "<<tol<<'\n';
        throw std::runtime_error(tag);
    }
}
Config fixture(){
    Config cfg;cfg.hr=75;
    for(const auto& name:{"LA","RA","LV","RV"}){
        Node n;n.name=name;n.activation=Activation::mynard;n.vinit=100;n.v0=10;
        n.ep=n.name=="LV"?1.:.5;n.kappa=2;n.tau1=.2;n.tau2=.36;n.m1=1.32;n.m2=21.9;
        cfg.nodes.push_back(n);
    }
    cfg.hearts.push_back({"H","LA","LV","RA","RV",.5,500,40,100});
    Node a;a.name="A";a.activation=Activation::pressure;a.pext=100;
    Node v;v.name="V";v.activation=Activation::pressure;v.pext=5;cfg.nodes.push_back(a);cfg.nodes.push_back(v);
    // Sealed ventricular pair: Esep=3. E_L=3/4, E_R=3/7.
    const double pl=(68.+(.5+270./7.)/4.)/(1-1./28.),pr=.5+270./7.+pl/7.;
    const double q=95./59.4,pa=100-26.4*q,pv=5+11*q;
    for(const auto& wall:{"LV","RV","septum"}){
        const std::string name=wall;
        const double depth=name=="LV"?.85:name=="RV"?.25:.35,vent=name=="RV"?pr:pl;
        const double outer=name=="septum"?pr:.5;
        const double pim=(1-depth)*outer+depth*vent+8.2*vent/90.;
        add_coronary_layer(cfg,{"C"+name,"A","V","H",name,depth,8.2,.02,.05,.834,2.667,pa-pim,pv-pim,26.4,22,11});
    }
    return cfg;
}
void component(){
    const auto cfg=fixture();
    HybridNetwork net(cfg);auto s=net.initial();
    const double exact=95./59.4;
    for(const auto& d:cfg.coronary)for(const auto& port:{".in",".mid",".out"})
        near(s.value.x[net.dof("Q_"+d.name+port)],exact,1e-8,"steady flow");
    for(int i=1;i<=200;++i)s=net.advance(s,i*.004).state;
    near(net.invariant(s),410.503,1e-8,"steady inventory");
    near(net.exchange(s),0,1e-8,"steady external ledger");
    for(const auto& d:cfg.coronary){
        near(s.value.x[net.dof("V_"+d.name+".a")],d.v1,1e-8,"arterial volume");
        near(s.value.x[net.dof("V_"+d.name+".v")],d.v2,1e-8,"venous volume");
    }
    // Independent finite difference of every coronary constitutive row,
    // at an off-equilibrium state with signed reverse pressure gradients.
    CoronaryMechanics law(cfg,[&](const std::string& n){return net.dof(n);},
        [&](const std::string& n){return net.dof(n);});
    auto x=s.value.x;
    x[net.dof("V_CLV.a")]*=.63;x[net.dof("V_CLV.v")]*=1.1;
    x[net.dof("P_CLV.a")]+=30;x[net.dof("P_RV")]-=3;
    const auto n=x.size();Matrix j(n,Vector(n));law.jacobian(x,j);
    double error=0;
    for(std::size_t k=0;k<n;++k){
        auto a=x,b=x;const double h=1e-6*std::max(1.,std::abs(x[k]));
        a[k]+=h;b[k]-=h;
        Vector fa(n),fb(n);law.residual(a,fa);law.residual(b,fb);
        for(std::size_t i=0;i<n;++i){
            const double exact_fd=(fa[i]-fb[i])/(2*h);
            error=std::max(error,std::abs(j[i][k]-exact_fd)/std::max(1.,std::abs(exact_fd)));
        }
    }
    if(error>2e-7)throw std::runtime_error("Coronary Jacobian");
    x[net.dof("V_CLV.a")]=1e-9;Vector f(n);law.residual(x,f);law.jacobian(x,j);
    if(!implicit_detail::finite(f))throw std::runtime_error("Tiny positive volume rejected");
    x[net.dof("V_CLV.a")]=0;bool reject=false;
    try{law.residual(x,f);}catch(const SolveFailure&){reject=true;}
    if(!reject)throw std::runtime_error("Zero effective volume silently regularized");
    std::cout<<std::setprecision(17)<<"steady LV/RV/septum flow "<<exact<<" Jacobian max relative "<<error<<'\n';
}
void transient(){
    auto cfg=fixture();for(auto& n:cfg.nodes)if(n.name=="A")n.pext=72;
    HybridNetwork net(cfg);TimeControls c;c.adaptive=true;c.initial_dt=.01;c.max_dt=.02;c.relative=1e-5;c.absolute_factor=1e-7;
    HybridTimeIntegrator t(net,net.initial(),c);
    auto a=t.advance(.8);
    if(a.stats.bdf2==0||a.stats.rejected==0||a.stats.max_accepted_estimate>1)
        throw std::runtime_error("Coronary adaptive path not exercised");
    near(a.stats.max_inventory_drift,0,1e-7,"adaptive external ledger");
    near(a.stats.max_local_balance,0,1e-7,"adaptive local ledger");
    for(const auto& d:cfg.coronary)for(const auto& port:{".a",".v"})
        if(!(a.state.value.x[net.dof("V_"+d.name+port)]>0))throw std::runtime_error("Negative coronary volume");
    std::cout<<"adaptive coronary BDF2 "<<a.stats.bdf2<<" BE "<<a.stats.be<<" rejected "<<a.stats.rejected
        <<" inventory "<<a.stats.max_inventory_drift<<" local "<<a.stats.max_local_balance<<'\n';
}
void invalid(){
    auto cfg=fixture();cfg.branches.push_back({"third","A","CLV.a",1});
    bool bad=false;try{(void)HybridNetwork(cfg);}catch(const std::invalid_argument&){bad=true;}
    if(!bad)throw std::runtime_error("Third port accepted");
    cfg=fixture();cfg.coronary[0].heart="missing";bad=false;
    try{(void)HybridNetwork(cfg);}catch(const std::invalid_argument&){bad=true;}
    if(!bad)throw std::runtime_error("Missing heart accepted");
}
int main(){component();transient();invalid();}
