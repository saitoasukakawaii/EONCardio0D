#include <eoncardio0d/experimental/residual_network.hpp>
#include <eoncardio0d/experimental/feedback.hpp>
#include <array>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
using namespace eon::cardio::experimental;
namespace {
constexpr double pi=3.14159265358979323846, dt=.002;
const std::array<std::string,6> names{"LV","SA","SV","RV","PA","PV"};
const std::array<double,6> init{136.91132009709173,914.7740355065199,3207.3420590504875,122.66117188973718,157.66657507044982,610.6448383857138};
const std::array<double,6> vzero{15,715,2500,15,90,490};
const std::array<double,6> compliance{9.69,2,100,19.29,3.4,9};
struct Controls {double hr=70,r=1,contract=1,v0=2500;};
double activation(double phase){
    const double scale=std::sqrt(70./60.),start=.12*scale,rise=.30*scale,fall=.15*scale;
    phase-=std::floor(phase);
    if(phase<start||phase>start+rise+fall)return 0;
    if(phase<=start+rise)return .5*(1-std::cos(pi*(phase-start)/rise));
    return .5*(1+std::cos(pi*(phase-start-rise)/fall));
}
ResidualNetwork model(const Controls& c,double t0,double phase0,bool pump,double speed,double loss){
    std::vector<ResidualNode> nodes;
    for(std::size_t i=0;i<names.size();++i){
        ResidualNode n;n.name=names[i];n.initial_volume=init[i];n.unstressed_volume=i==2?c.v0:vzero[i];
        const double ep=1/compliance[i];
        if(i==0||i==3){
            const double es=i==0?2.5:1./1.3;
            n.elastance=[=](double t){return ep+c.contract*(es-ep)*activation(phase0+(t-t0)*c.hr/60);};
        }else n.elastance=constant(ep);
        n.external_pressure=constant(i==1||i==2?0.:-4.);
        n.supply=constant(i==2?loss:0.);
        nodes.push_back(n);
    }
    std::vector<ResidualBranch> branches;
    const auto link=[&](std::string name,std::size_t i,std::size_t j,double resistance,bool diode){
        ResidualBranch b;b.name=std::move(name);b.from=names[i];b.to=names[j];b.r=resistance;b.diode=diode;branches.push_back(b);
    };
    link("AV",0,1,.006,true);link("SYS",1,2,c.r,false);link("TV",2,3,.04,true);
    link("PUL",3,4,.006,true);link("LUNG",4,5,.07,false);link("MV",5,0,.006,true);
    if(pump){ResidualBranch b;b.name="PUMP";b.from="LV";b.to="SA";b.r=.12;b.l=.005;b.k=.0006;
        b.head=constant(90*std::pow(speed/3000,2));branches.push_back(b);}
    return ResidualNetwork(std::move(nodes),std::move(branches));
}
void replay(const std::string& path,bool pump,bool feedback){
    std::ofstream out(path);if(!out)throw std::runtime_error("cannot open result");
    Controls c;PhaseClock clock(0,70);
    DelayedFirstOrder hr(0,70,70,1.2,.2,45,140),r(0,1,1,2,.4,.5,2.5),
        contract(0,1,1,1.5,.4,.5,2),v0(0,2500,2500,4,.6,2100,2800);
    double filtered=100;
    auto net=model(c,0,0,pump,3000,0);auto state=net.initial();const double inventory=net.inventory(state);
    out<<"t_s,phase,hr_used,R_used,contract_used,V0_used,speed_rpm,supply_ml_s,filtered_P,hr_next,R_next,contract_next,V0_next,";
    for(const auto& n:net.names())out<<n<<',';
    out<<"inventory_error_ml,scaled_residual\n"<<std::setprecision(17);
    for(unsigned i=1;i<=6000;++i){
        const double t=i*dt,t0=(i-1)*dt;
        const double speed=t0>=6?3300:3000,loss=t0>=2&&t0<4?-20:0;
        net=model(c,t0,clock.phase(),pump,speed,loss);
        state=implicit_step(net.system(),t,state);
        filtered+=(-std::expm1(-dt/.5))*(state.x[net.dof("P_SA")]-filtered);
        const double e=100-filtered;
        Controls next;
        if(feedback){next.hr=hr.advance(t,70+.8*e);next.r=r.advance(t,1+.012*e);
            next.contract=contract.advance(t,1+.012*e);next.v0=v0.advance(t,2500-5*e);}
        clock.advance(t,next.hr);
        const double err=net.inventory(state)-net.external_volume(state)-inventory;
        if(std::abs(err)>1e-7)throw std::runtime_error("Inventory drift");
        out<<t<<','<<clock.phase()<<','<<c.hr<<','<<c.r<<','<<c.contract<<','<<c.v0<<','<<(pump?speed:0)<<','<<loss<<','<<filtered<<','
           <<next.hr<<','<<next.r<<','<<next.contract<<','<<next.v0<<',';
        for(double x:state.x)out<<x<<',';
        out<<err<<','<<state.scaled_residual<<'\n';
        c=next;
    }
    if(!out)throw std::runtime_error("result write failed");
}
}
int main(int argc,char** argv){
    try{
        if(argc!=3)throw std::invalid_argument("usage: control-replay MODE OUTPUT.csv (fixed|feedback|pump|combined)");
        const std::string mode=argv[1];
        if(mode!="fixed"&&mode!="feedback"&&mode!="pump"&&mode!="combined")throw std::invalid_argument("unknown mode");
        replay(argv[2],mode=="pump"||mode=="combined",mode=="feedback"||mode=="combined");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
