// Chugunova et al. (2019), Table 1 and Eqs. (1)-(8), DOI:10.1186/s40929-019-0019-9.
// Standalone source-scoped replay; no production-kernel or legacy threshold changes.
#include <eoncardio0d/experimental/residual_network.hpp>
#include <array>
#include <iomanip>
#include <iostream>
#include <string>

using namespace eon::cardio::experimental;
using Volumes=std::array<double,3>;
ResidualNode storage(const std::string& name,double volume,double c,double basal) {
    ResidualNode n;
    n.name=name;n.initial_volume=volume;n.elastance=constant(1/c);
    // The published systolic intercept is -500 mL, not a negative physical
    // blood volume. Represent the identical linear law by an affine offset.
    n.unstressed_volume=std::max(0.,basal);
    n.external_pressure=constant((n.unstressed_volume-basal)/c);
    return n;
}
ResidualBranch resistor(const std::string& name,const std::string& from,const std::string& to,double resistance) {
    ResidualBranch b;b.name=name;b.from=from;b.to=to;b.r=resistance;return b;
}
double difference(const Volumes& a,const Volumes& b) {
    double e=0;
    for(std::size_t i=0;i<a.size();++i)e=std::max(e,std::abs(a[i]-b[i]));
    return e;
}
Volumes phase(Volumes v,bool systole,int n,bool emit) {
    const int count=systole?3*n/10:7*n/10;
    const double start=systole?.7:0.;
    const double initial_total=v[0]+v[1]+v[2];
    std::vector<ResidualBranch> branches{resistor("c","a","v",1.02)};
    // Exact scheduled closure: absent branch has zero flow. The open
    // branch follows the paper's linear resistance equation, not a diode.
    if(systole)branches.push_back(resistor("a","h","a",.03));
    else branches.push_back(resistor("p","v","h",.174));
    ResidualNetwork net({storage("a",v[0],1.25,1000.),
                         storage("v",v[1],62.5,2500.),
                         storage("h",v[2],systole?5.:10.,systole?-500.:0.)},
                         std::move(branches));
    NewtonOptions options;options.scaled_residual_tolerance=1e-9;
    auto system=net.system();
    auto previous=net.initial(start,options),older=previous;
    const auto value=[&](const ImplicitState& s,const std::string& name){return s.x.at(net.dof(name));};
    const auto inspect=[&](const ImplicitState& s,int step){
        if(std::abs(net.inventory(s)-initial_total)>1e-5||
           std::abs(net.inventory(s)-5000.)>1e-4||
           std::abs(net.external_volume(s))>1e-9)
            throw std::runtime_error("Closed circulation conservation failed");
        if(emit) {
            const double qa=systole?value(s,"Q_a"):0.;
            const double qp=systole?0.:value(s,"Q_p");
            const double qc=value(s,"Q_c");
            if(std::min({qa,qp,qc})< -1e-8)throw std::runtime_error("Published forward flow assumption failed");
            std::cout<<(systole?1:0)<<','<<step<<','<<s.time_s<<','
                     <<value(s,"V_a")<<','<<value(s,"V_v")<<','<<value(s,"V_h")<<','
                     <<value(s,"P_a")<<','<<value(s,"P_v")<<','<<value(s,"P_h")<<','
                     <<qa<<','<<qc<<','<<qp<<','<<net.external_volume(s)<<'\n';
        }
    };
    inspect(previous,0);
    for(int i=1;i<=count;++i){
        auto next=implicit_step(system,start+static_cast<double>(i)/static_cast<double>(n),
                                previous,i==1?nullptr:&older,options);
        if(next.order!=(i==1?1u:2u))throw std::runtime_error("Unexpected integration order");
        inspect(next,i);
        older=std::move(previous);previous=std::move(next);
    }
    return {value(previous,"V_a"),value(previous,"V_v"),value(previous,"V_h")};
}
Volumes cycle(Volumes v,int n,bool emit) {
    // Preserve all three volumes at switches. Rebuild consistent pressure
    // and algebraic flow, restarting BDF2 history with a BE step.
    return phase(phase(v,false,n,emit),true,n,emit);
}
int main(int argc,char** argv) {
    try {
        if(argc!=2)throw std::invalid_argument("usage: replay steps-per-cycle");
        const int n=std::stoi(argv[1]);
        if(n<100||n>20000||n%10!=0)throw std::invalid_argument("Invalid resolution");
        Volumes v{1120.,3800.,80.}; // independent positive initial state, total 5 L
        bool converged=false;
        for(int k=1;k<=80;++k){
            const auto next=cycle(v,n,false);
            const double e=difference(v,next);v=next;
            if(e<1e-7){
                std::cerr<<std::setprecision(17)<<"periodic_cycles="<<k<<" closure_ml="<<e<<'\n';
                converged=true;break;
            }
        }
        if(!converged)throw std::runtime_error("Periodic orbit did not converge");
        std::cout<<std::setprecision(17)<<"phase,step,t,Va,Vv,Vh,Pa,Pv,Ph,Qa,Qc,Qp,external_ml\n";
        const auto end=cycle(v,n,true);
        if(difference(v,end)>1e-7)throw std::runtime_error("Periodic replay closure failed");
        return 0;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
