#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <iomanip>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio;
using namespace eon::cardio::experimental;

void near(double a,double b,double tol,const char* name){
    if(!std::isfinite(a)||std::abs(a-b)>tol){
        std::cerr<<std::setprecision(17)<<name<<": "<<a<<" vs "<<b<<" limit "<<tol<<'\n';
        throw std::runtime_error(name);
    }
}
void diaphragm(){
    Config c;c.hr=60;
    Node a;a.name="A";a.ep=.2;a.vinit=50;
    Node b;b.name="V";b.ep=.3;b.vinit=60;
    c.nodes={a,b};c.diaphragms.push_back({"D","A","V",.0004,.00047,9000,.0004,2.5,20});
    HybridNetwork net(c);auto s=net.initial();
    double x=0,w=0,maxerr=0;
    const auto& k=c.diaphragms[0];
    const double sweep=1e6*k.area,pressure_force=133.322*k.area;
    const double stiffness=k.ke-pressure_force*(a.ep+b.ep)*sweep;
    const double F=k.ksta*a.ep-k.kstv*b.ep+pressure_force*(b.ep*b.vinit-a.ep*a.vinit);
    for(int i=1;i<=1000;++i){
        const double t=i*.0001,h=t-s.value.time_s;
        const auto z=net.advance(s,t);
        // Independently eliminate both conserved volumes in the constant
        // coefficient oscillator and solve its 2x2 BE step analytically.
        w=(k.mass*w+h*(F-stiffness*x))/(k.mass+h*k.kf+h*h*stiffness);
        x+=h*w;
        const auto& y=z.state.value.x;
        maxerr=std::max(maxerr,std::abs(y[net.dof("KG_m_D")]-x));
        near(y[net.dof("KG_m_D")],x,1e-10,"KG position");
        near(y[net.dof("KG_m_s_D")],w,1e-8,"KG velocity");
        near(y[net.dof("V_A")],a.vinit-sweep*x,1e-8,"A sweep");
        near(y[net.dof("V_V")],b.vinit+sweep*x,1e-8,"V sweep");
        near(net.inventory(z.state),110,1e-8,"KG inventory");
        s=z.state;
    }
    std::cout<<std::setprecision(17)<<"KG analytic max position error "<<maxerr<<'\n';
}
void pericardium(){
    Config cfg;cfg.hr=60;
    const std::array<std::string,4> names{"LA","RA","LV","RV"};
    for(std::size_t i=0;i<4;++i){
        Node n;n.name=names[i];n.activation=Activation::mynard;
        n.ep=.1*(static_cast<double>(i)+1);n.vinit=50+10*static_cast<double>(i);
        n.v0=5;n.kappa=2;n.ks=.001;n.mu_av=i<2?.03:0;
        n.tau1=.1;n.tau2=.3;n.m1=2;n.m2=10;cfg.nodes.push_back(n);
    }
    cfg.hearts.push_back({"H","LA","LV","RA","RV",.5,300,40,100});
    Branch r{"cross","LA","RA",2};cfg.branches.push_back(r);
    Branch b{"bed","LV","RV"};b.bed=Bed{.5,20,0,0};cfg.branches.push_back(b);
    HybridNetwork net(cfg);auto s=net.initial();
    double max_error=0;
    for(int step=0;step<=1000;++step){
        const auto& y=s.value.x;double total=100;
        for(const auto& n:names)total+=y[net.dof("V_"+n)];
        const double pc=.5*std::exp((total-300)/40);
        near(y[net.dof("Ppc_H")],pc,1e-8,"pericardium");
        const double q=y[net.dof("Q_cross")],qb=y[net.dof("Q_bed")];
        const std::array<double,4> flow{q,-q,qb,-qb};
        near(q,(y[net.dof("P_LA")]-y[net.dof("P_RA")])/2,1e-8,"signed resistance");
        const double p1=y[net.dof("P_LV")],p2=y[net.dof("P_RV")];
        near(qb,(p1-p2)*std::max(0.,p1)/10,1e-8,"bed");
        // Solve each pressure pair explicitly, not with residual Newton.
        for(std::size_t i:{std::size_t{0},std::size_t{2}}){
            const auto& a=cfg.nodes[i];const auto& bnode=cfg.nodes[i+1];
            const double sep=2*(a.ep+bnode.ep);
            const double na=a.ep*sep/(a.ep+sep)-a.mu_av/1333.22*flow[i|2];
            const double nb=bnode.ep*sep/(bnode.ep+sep)-bnode.mu_av/1333.22*flow[(i+1)|2];
            const double ra=pc+na*(y[net.dof("V_"+a.name)]-a.v0)*(1-a.ks*flow[i]);
            const double rb=pc+nb*(y[net.dof("V_"+bnode.name)]-bnode.v0)*(1-bnode.ks*flow[i+1]);
            const double pa=(ra+na/sep*rb)/(1-na*nb/(sep*sep));
            const double pb=rb+nb/sep*pa;
            max_error=std::max({max_error,std::abs(y[net.dof("P_"+a.name)]-pa),std::abs(y[net.dof("P_"+bnode.name)]-pb)});
            near(y[net.dof("P_"+a.name)],pa,1e-8,"Mynard left");
            near(y[net.dof("P_"+bnode.name)],pb,1e-8,"Mynard right");
        }
        near(net.inventory(s),260,1e-8,"four chamber inventory");
        if(step<1000)s=net.advance(s,(step+1)*.001).state;
    }
    std::cout<<"Four chamber independent pressure elimination max error "<<max_error<<'\n';
}
void reject(){
    Config cfg;Node a;a.name="A";a.ep=1;a.vinit=1;a.activation=Activation::mynard;
    a.tau1=.1;a.tau2=.3;a.m1=2;a.m2=10;cfg.nodes={a};
    bool bad=false;try{(void)HybridNetwork(cfg);}catch(const std::invalid_argument&){bad=true;}
    if(!bad)throw std::runtime_error("Uncoupled Mynard accepted");
}
int main(){diaphragm();pericardium();reject();}
