#include <eoncardio0d/experimental/cvsim21.hpp>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <string>

namespace cv=eon::cardio::experimental::cvsim21;
cv::Parameters read_params(const char* file){
    std::ifstream f(file);cv::Parameters p{};
    for(std::size_t i=0;i<p.size();++i){std::size_t n;if(!(f>>n>>p[i])||n!=i)throw std::runtime_error("parameter file");}
    return p;
}
void header(){
    std::cout<<"time_s,hr_signal,atrial_s,ventricular_s,PR_s,Ta_s,Tv_s,HR_sum,clock_count,beats,angle_deg,Pth,carotid,loss_ml";
    for(int i=0;i<21;++i)std::cout<<",P"<<i;
    for(int i=0;i<21;++i)std::cout<<",V"<<i;
    for(int i=0;i<24;++i)std::cout<<",Q"<<i;
    for(int i=0;i<4;++i)std::cout<<",R"<<i;
    for(int i=0;i<4;++i)std::cout<<",V0_"<<i;
    std::cout<<",C_RV,C_LV,C_RV_latched,C_LV_latched,source_V12_ml\n";
}
void row(const cv::Model& m){
    const auto f=m.fields();const auto& c=m.clock();const auto& e=m.effects();
    std::cout<<m.time()<<','<<e.hr<<','<<c.a<<','<<c.v<<','<<c.pr<<','<<c.ta<<','<<c.tv<<','<<c.sum_hr<<','<<c.count<<','<<c.beats
        <<','<<f.forcing.angle_deg<<','<<f.forcing.thoracic<<','<<f.forcing.carotid<<','<<m.loss();
    for(double x:f.pressure)std::cout<<','<<x;
    for(double x:m.volume())std::cout<<','<<x;
    for(double x:f.flow)std::cout<<','<<x;
    for(double x:e.resistance)std::cout<<','<<x;
    for(double x:e.v0)std::cout<<','<<x;
    for(double x:e.compliance)std::cout<<','<<x;
    for(double x:c.latched)std::cout<<','<<x;
    std::cout<<','<<(f.pressure[12]>0?m.volume()[12]:e.v0[3])<<'\n';
}
int main(int argc,char** argv){
    try{
        if(argc<3)throw std::invalid_argument("cvsim21 PARAMS clock | return-probe | INITIAL MODE DENOM SECONDS");
        const auto p=read_params(argv[1]);std::cout<<std::setprecision(17);
        if(argc==3&&std::string(argv[2])=="clock"){
            auto c=cv::Clock::initial(p);double t=0,h,hr,cr,cl;
            std::cout<<"time_s,atrial_s,ventricular_s,PR_s,Ta_s,Tv_s,old_atrial_s,pending_ventricular_s,pending_PR,pending_Ta,pending_Tv,HR_sum,count,beats,CR,CL\n";
            while(std::cin>>h>>hr>>cr>>cl){
                c=c.advance(p,h,hr,{cr,cl});t+=h;
                std::cout<<t<<','<<c.a<<','<<c.v<<','<<c.pr<<','<<c.ta<<','<<c.tv<<','<<c.old_a<<','<<c.next_v
                    <<','<<c.pending_pr<<','<<c.pending_ta<<','<<c.pending_tv<<','<<c.sum_hr<<','<<c.count<<','<<c.beats
                    <<','<<c.latched[0]<<','<<c.latched[1]<<'\n';
            }
            return std::cin.eof()?0:3;
        }
        if(argc==3&&std::string(argv[2])=="return-probe"){
            cv::TiltSchedule tilt;tilt.enabled=true;
            std::cout<<"time_s,angle_deg,loss_ml,leak_ml_s\n";
            for(double t:{43.999,44.,44.001,45.,46.,47.,47.999,48.,48.001}){
                const auto s=cv::stress(p,tilt,t);
                std::cout<<t<<','<<s.angle_deg<<','<<s.loss<<','<<s.leak<<'\n';
            }
            return 0;
        }
        if(argc!=6)throw std::invalid_argument("cvsim21 PARAMS INITIAL MODE DENOM SECONDS");
        std::ifstream f(argv[2]);cv::V21 pressure{},initial{};
        for(std::size_t i=0;i<pressure.size();++i)if(!(f>>pressure[i]>>initial[i]))throw std::runtime_error("initial file");
        const std::string mode=argv[3];
        const bool tilt=mode=="tilt-off"||mode=="tilt-both"||mode=="recovery";
        const bool feedback=mode=="both"||mode=="tilt-both"||mode=="recovery";
        if(!tilt&&!feedback&&mode!="off")throw std::invalid_argument("mode");
        const int denom=std::stoi(argv[4]),seconds=std::stoi(argv[5]);
        if((denom!=2048&&denom!=4096&&denom!=8192&&denom!=16384&&denom!=32768)||seconds<1||seconds>120)throw std::invalid_argument("grid");
        cv::TiltSchedule schedule;schedule.enabled=tilt;
        cv::Model model(p,pressure,schedule,feedback,feedback);
        for(std::size_t i=0;i<21;++i)if(i!=12&&std::abs(model.volume()[i]-initial[i])>1e-8)
            throw std::runtime_error("Initial pressure/volume mismatch");
        header();row(model);const double h=1./denom;
        for(int i=1;i<=seconds*denom;++i){model.advance(h);if(i%(denom/128)==0)row(model);}
        std::cerr<<std::setprecision(17)<<"{\"initial_volume_ml\":"<<model.initial_volume()
            <<",\"max_mass_error_ml\":"<<model.mass_error()<<",\"max_local_error_ml\":"<<model.local_error()
            <<",\"max_venous_remap_error_mmHg\":"<<model.remap_error()<<",\"final_loss_ml\":"<<model.loss()<<"}\n";
        return std::cout?0:4;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
