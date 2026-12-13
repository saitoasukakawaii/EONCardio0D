#include <eoncardio0d/experimental/residual_network.hpp>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio::experimental;
void near(double value,double expected,double tol) {
    if(!std::isfinite(value)||std::abs(value-expected)>tol) {
        std::cerr<<std::setprecision(17)<<value<<" vs "<<expected<<" (tol "<<tol<<")\n";
        throw std::runtime_error("Residual network analytic comparison");
    }
}
ResidualNode storage(const std::string& name,double v,double c) {
    ResidualNode n;n.name=name;n.initial_volume=v;n.elastance=constant(1/c);return n;
}
ResidualNode pressure(const std::string& name,double p) {
    ResidualNode n;n.name=name;n.kind=NodeKind::pressure;n.external_pressure=constant(p);return n;
}
ResidualBranch resistor(const std::string& name,const std::string& a,const std::string& b,double r) {
    ResidualBranch z;z.name=name;z.from=a;z.to=b;z.r=r;return z;
}
ImplicitState integrate(const ResidualNetwork& net,int steps,double dt) {
    auto model=net.system();
    auto old=net.initial(),prev=old;
    const double initial=net.inventory(prev);
    for(int i=1;i<=steps;++i) {
        auto next=implicit_step(model,dt*static_cast<double>(i),prev,i==1?nullptr:&old);
        near(net.inventory(next)-initial,net.external_volume(next),1e-7);
        old=prev;prev=std::move(next);
    }
    return prev;
}
void rcr_junction() {
    ResidualNode j;j.name="J";j.kind=NodeKind::junction;
    ResidualNetwork net({pressure("In",12),j,storage("C",0,3),pressure("Out",0)},
        {resistor("R1","In","J",1),resistor("R2","J","C",1),resistor("Rd","C","Out",4)});
    auto initial=net.initial();
    near(initial.x[net.dof("P_J")],6,1e-8);
    near(initial.x[net.dof("Q_R1")],6,1e-8);
    auto last=integrate(net,400,.005);
    near(last.x[net.dof("V_C")],24*(1-std::exp(-.5)),4e-5);
    near(last.x[net.dof("Q_R1")],last.x[net.dof("Q_R2")],1e-8);
    // Compare independently assembled analytic and difference Jacobian paths.
    auto a=net.system(),b=a;b.jacobian={};
    NewtonOptions o;o.scaled_residual_tolerance=1e-13;
    auto xa=implicit_step(a,.01,initial,nullptr,o),xb=implicit_step(b,.01,initial,nullptr,o);
    for(std::size_t i=0;i<xa.x.size();++i) near(xa.x[i],xb.x[i],1e-9);
}
void pump() {
    auto p=resistor("pump","A","B",2);p.l=.1;p.k=.05;
    p.head=[](double t){return std::min(5.,2.5*t);};
    ResidualNetwork net({storage("A",8,2),storage("B",12,3)},{p,resistor("return","B","A",4)});
    auto last=integrate(net,2000,.02);
    // Independent algebraic equilibrium: 5=6Q+.05Q^2, P_B-P_A=4Q.
    const double q=10/(6+std::sqrt(36+1.));
    near(last.x[net.dof("Q_pump")],q,1e-7);
    near(last.x[net.dof("Q_return")],q,1e-7);
    near(last.x[net.dof("P_B")]-last.x[net.dof("P_A")],4*q,1e-7);
    near(net.inventory(last),20,1e-7);
    near(net.external_volume(last),0,1e-9);
}
void supply_viscosity() {
    auto n=storage("S",10,2);
    n.elastance=[](double t){return 0.5+.1*t;};
    n.external_pressure=constant(1);
    n.viscosity=.1;n.pressure_viscosity=.0005;
    n.supply=[](double t){return 2-.5*t;};
    ResidualNetwork net({n},{});
    auto last=integrate(net,800,.005);
    const double t=4,flow=2-.5*t,v=10+2*t-.25*t*t;
    near(net.inventory(last),v,2e-5);
    const double p=(1+(.5+.1*t)*v+.1*flow)/(1-.0005*flow);
    near(last.x[net.dof("P_S")],p,2e-5);
    near(net.external_volume(last),v-10,2e-5);
}
void nonlinear_and_diode() {
    auto n=storage("N",10,4);n.unstressed_volume=10;n.beta=.02;
    n.supply=constant(1);
    ResidualNetwork net({n},{});
    auto last=integrate(net,100,.01);
    near(last.x[net.dof("P_N")],-std::log1p(-.005)/.02,1e-8);
    auto b=resistor("D","A","B",2);b.k=.5;b.diode=true;
    b.head=[](double t){return 4*t;};
    ResidualNetwork diode({pressure("A",3),pressure("B",5)},{b});
    auto old=diode.initial();
    near(old.x[diode.dof("Q_D")],0,1e-8);
    auto a=implicit_step(diode.system(),.25,old);
    near(a.x[diode.dof("Q_D")],0,1e-8);
    auto z=implicit_step(diode.system(),1.,a);
    near(z.x[diode.dof("Q_D")],-2+std::sqrt(8.),1e-8);
    near(diode.external_volume(z),0,1e-8);
    b.l=.1;bool rejected=false;
    try {(void)ResidualNetwork({pressure("A",3),pressure("B",5)},{b});}
    catch(const std::invalid_argument&) {rejected=true;}
    if(!rejected) throw std::runtime_error("Inertial diode should require explicit event formulation");
}
int main(){
    rcr_junction();pump();supply_viscosity();nonlinear_and_diode();
    std::cout<<"Assembled RCR, zero-storage junction, pump, variable elastance, signed supply, exponential storage and diode passed\n";
}
