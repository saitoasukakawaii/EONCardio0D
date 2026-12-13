#include <eoncardio0d/experimental/event_clock.hpp>
#include <iostream>
#include <iomanip>

namespace cv=eon::cardio::experimental::cvsim21;
void check(bool b,const char* what){if(!b)throw std::runtime_error(what);}
cv::Parameters params(){
    cv::Parameters p{};p[90]=60;p[118]=.1;p[119]=.1;p[120]=.2;
    p[43]=p[45]=p[49]=p[51]=10;p[44]=p[46]=p[50]=p[52]=1;return p;
}
int main(){
    auto p=params();cv::EventClock c(p);
    double atrial=-1,ventricular=-1,max_jump=0;
    for(double target:{.4,.8,1.2}){
        const double hr=target==.4?60:120;
        while(c.time()<target){
            const double end=std::min(target,c.next_boundary(hr));
            auto old=c.compliance(end);
            const auto e=c.accept(end,hr,{.6,.8});
            if(e.atrium&&atrial<0)atrial=end;
            if(e.ventricle&&end>.4&&ventricular<0)ventricular=end;
            auto next=c.compliance(end);
            for(std::size_t i=0;i<4;++i)max_jump=std::max(max_jump,std::abs(next[i]-old[i]));
        }
    }
    check(std::abs(atrial-.7)<1e-12,"Piecewise phase integral");
    check(std::abs(ventricular-(.7+.1*std::sqrt(.7)))<1e-12,"AV delay");
    check(max_jump<1e-10,"Cardiac compliance reset continuity");
    // A very high command must not overlap the active ventricular pulse.
    cv::EventClock fast(p);double last_v=-10,old_tv=0;std::size_t nv=0;
    while(fast.time()<3){
        const double t=std::min(3.,fast.next_boundary(480));
        const auto old=fast.compliance(t);const auto e=fast.accept(t,480,{.5,.7});
        if(e.ventricle){
            check(t>=last_v+1.5*old_tv-1e-12,"V refractory");
            last_v=t;old_tv=fast.tv();++nv;
        }
        const auto next=fast.compliance(t);
        for(std::size_t i=0;i<4;++i)check(std::abs(next[i]-old[i])<1e-10,"Fast cardiac reset");
    }
    check(nv>1,"High rate test did not exercise pulses");
    bool rejected=false;try{(void)fast.accept(4,60,{.5,.7});}catch(const std::invalid_argument&){rejected=true;}
    check(rejected&&fast.time()==3,"Event overshoot mutated clock");
    std::cout<<std::setprecision(17)<<"clock analytic atrial "<<atrial<<" ventricular "<<ventricular
        <<" compliance jump "<<max_jump<<" fast ventricular events "<<nv<<'\n';
}
