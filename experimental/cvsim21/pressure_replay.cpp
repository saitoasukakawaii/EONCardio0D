#include <eoncardio0d/experimental/source_pressure.hpp>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <string>

namespace cv=eon::cardio::experimental::cvsim21;
void header(){
    std::cout<<"time_s,hr_signal,atrial_s,ventricular_s,PR_s,Ta_s,Tv_s,HR_sum,clock_count,beats,angle_deg,Pth,carotid,loss_ml";
    for(int i=0;i<21;++i)std::cout<<",P"<<i;
    for(int i=0;i<21;++i)std::cout<<",V"<<i;
    for(int i=0;i<24;++i)std::cout<<",Q"<<i;
    for(int i=0;i<4;++i)std::cout<<",R"<<i;
    for(int i=0;i<4;++i)std::cout<<",V0_"<<i;
    std::cout<<",C_RV,C_LV,C_RV_latched,C_LV_latched,source_V12_ml\n";
}
void row(const cv::SourcePressureModel& m){
    const auto f=m.fields();const auto& c=m.clock();const auto& e=m.effects();const auto v=m.volume();
    std::cout<<m.time()<<','<<e.hr<<','<<c.a<<','<<c.v<<','<<c.pr<<','<<c.ta<<','<<c.tv<<','<<c.sum_hr<<','<<c.count<<','<<c.beats
        <<','<<f.forcing.angle_deg<<','<<f.forcing.thoracic<<','<<f.forcing.carotid<<','<<m.loss();
    for(double x:f.pressure)std::cout<<','<<x;
    for(double x:v)std::cout<<','<<x;
    for(double x:f.flow)std::cout<<','<<x;
    for(double x:e.resistance)std::cout<<','<<x;
    for(double x:e.v0)std::cout<<','<<x;
    for(double x:e.compliance)std::cout<<','<<x;
    for(double x:c.latched)std::cout<<','<<x;
    std::cout<<','<<(f.pressure[12]>0?v[12]:e.v0[3])<<'\n';
}
int main(int argc,char** argv){
    try{
        if(argc!=4)throw std::invalid_argument("pressure-comparator PARAMS INITIAL DENOM");
        std::ifstream a(argv[1]),b(argv[2]);cv::Parameters p{};cv::V21 x{},v{};
        for(std::size_t i=0;i<p.size();++i){std::size_t n;if(!(a>>n>>p[i])||n!=i)throw std::runtime_error("parameter input");}
        for(std::size_t i=0;i<x.size();++i)if(!(b>>x[i]>>v[i]))throw std::runtime_error("initial input");
        const int n=std::stoi(argv[3]);if(n!=4096&&n!=8192)throw std::invalid_argument("comparison grid");
        cv::TiltSchedule tilt;tilt.enabled=true;
        cv::SourcePressureModel m(p,x,tilt,true);
        std::cout<<std::setprecision(17);header();row(m);
        for(int i=1;i<=40*n;++i){m.advance(1./n);if(i%(n/128)==0)row(m);}
        std::cerr<<std::setprecision(17)<<"{\"source_pressure_max_inventory_drift_ml\":"<<m.drift()
            <<",\"latched_compliance_changes\":"<<m.latch_changes()
            <<",\"max_fixed_pressure_latch_volume_difference_ml\":"<<m.latch_jump()<<"}\n";
        return std::cout?0:4;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
