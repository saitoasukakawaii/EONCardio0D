#include <eoncardio0d/experimental/bound_feedback.hpp>
#include <iostream>
#include <iomanip>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace bf=bound_feedback;
void check(bool b,const char* s){if(!b)throw std::runtime_error(s);}
int main(){
    auto cfg=parse_yaml("hr: 60\nmodules:\n - {type: Pressure, name: S, P: 80}\n - {type: C, name: A, C: 2, Vinit: 10, V0: 5}\n - {type: R, name: feed, from: S, to: A, R: 3}\n");
    bf::Controls c;c.control_dt=.125;c.max_dt=.01;
    bf::Binding r{"r","S","feed",bf::Kind::resistance_scale,100,.1,.05,.5,.25,.5,3};
    bf::Binding v{"v","S","A",bf::Kind::unstressed_volume,100,.1,-.1,.5,.25,0,10};
    bf::Network net(cfg,{r,v},c);
    double err=0;
    for(int i=1;i<=16;++i){
        const double t=static_cast<double>(i)/8;net.advance(t);
        auto z=net.channels();const double f=1-std::exp(-std::max(0.,t-.375)/.5);
        err=std::max({err,std::abs(z[0].applied-(1+f)),std::abs(z[1].applied-(5-2*f))});
    }
    check(err<1e-12,"Exact causal delayed response");
    check(net.stats().reset_volume_error==0&&net.stats().mass_error<1e-7,"Remap conservation");
    check(net.stats().ticks==16,"Fixed controller grid");
    bool bad=false;try{bf::Network dup(cfg,{r,r},c);}catch(const std::invalid_argument&){bad=true;}check(bad,"Duplicate binding accepted");
    bad=false;auto missing=r;missing.sensor="missing";
    try{bf::Network m(cfg,{missing},c);}catch(const std::invalid_argument&){bad=true;}check(bad,"Missing sensor accepted");
    bad=false;auto invalid=v;invalid.target="S";
    try{bf::Network m(cfg,{invalid},c);}catch(const std::invalid_argument&){bad=true;}check(bad,"Boundary V0 target accepted");
    std::cout<<std::setprecision(17)<<"Named causal binding error "<<err<<", ticks "<<net.stats().ticks
        <<", remap volume error "<<net.stats().reset_volume_error<<'\n';
}
