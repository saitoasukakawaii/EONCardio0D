#include <eoncardio0d/experimental/event_volume.hpp>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <string>
namespace cv=eon::cardio::experimental::cvsim21;
namespace fs=std::filesystem;
void row(std::ostream& f,const cv::EventVolumeModel& m){
    const auto x=m.fields();const auto& c=m.clock();const auto& e=m.effects();
    f<<m.time()<<','<<e.hr<<','<<c.phase()<<','<<c.last_a()<<','<<c.last_v()<<','<<c.atrial_count()<<','<<c.ventricular_count()
     <<','<<x.forcing.angle_deg<<','<<x.forcing.thoracic<<','<<m.loss()<<','<<c.ta()<<','<<c.tv()<<','<<c.pr()
     <<','<<c.latched()[0]<<','<<c.latched()[1]<<','<<c.ventricular_started();
    for(double a:x.p)f<<','<<a;
    for(double a:m.volume())f<<','<<a;
    for(double a:x.q)f<<','<<a;
    for(double a:e.resistance)f<<','<<a;
    for(double a:e.v0)f<<','<<a;
    for(double a:m.transport())f<<','<<a;
    f<<'\n';
}
int main(int argc,char** argv){
    try{
        if(argc!=8)throw std::invalid_argument("event-replay PARAMS INITIAL OUT off|tilt-both SECONDS CONTROL_HZ REL");
        std::ifstream a(argv[1]),b(argv[2]);cv::Parameters p{};cv::V21 x{},v{};
        for(std::size_t i=0;i<p.size();++i){std::size_t n;if(!(a>>n>>p[i])||n!=i)throw std::runtime_error("parameter input");}
        for(std::size_t i=0;i<x.size();++i)if(!(b>>x[i]>>v[i]))throw std::runtime_error("initial input");
        const std::string mode=argv[4];const bool feedback=mode=="tilt-both";
        if(!feedback&&mode!="off")throw std::invalid_argument("mode");
        const int seconds=std::stoi(argv[5]),hz=std::stoi(argv[6]);
        if(seconds<1||seconds>120||(hz!=128&&hz!=256&&hz!=512))throw std::invalid_argument("protocol");
        cv::EventControls ctl;ctl.control_dt=1./hz;ctl.relative=std::stod(argv[7]);
        ctl.volume_atol=ctl.relative*.05;ctl.pressure_atol=ctl.relative*.5;
        cv::TiltSchedule tilt;tilt.enabled=feedback;
        cv::EventVolumeModel m(p,x,tilt,feedback,ctl);
        for(std::size_t i=0;i<v.size();++i)if(i!=12&&std::abs(v[i]-m.volume()[i])>1e-8)
            throw std::runtime_error("source initial storage mismatch");
        const fs::path out=argv[3];if(!fs::create_directory(out))throw std::runtime_error("Output must be new");
        std::ofstream f(out/"waveform.csv"),ev(out/"events.csv"),summary(out/"summary.json");
        f<<std::setprecision(17)<<"time_s,hr,phase,last_a,last_v,na,nv,angle_deg,Pth,loss_ml,Ta,Tv,PR,CR,CL,has_v";
        for(int i=0;i<21;++i)f<<",P"<<i;
        for(int i=0;i<21;++i)f<<",V"<<i;
        for(int i=0;i<24;++i)f<<",Q"<<i;
        for(int i=0;i<4;++i)f<<",R"<<i;
        for(int i=0;i<4;++i)f<<",V0_"<<i;
        for(int i=0;i<24;++i)f<<",I"<<i;
        f<<'\n';row(f,m);
        for(int i=1;i<=seconds*hz;++i){m.advance(static_cast<double>(i)/hz);row(f,m);}
        ev<<std::setprecision(17)<<"time_s,atrial,ventricular,rr,phase,Ta,Tv,PR,last_a,last_v,CR,CL,pressure_jump\n";
        for(const auto& e:m.events())ev<<e.time<<','<<e.atrium<<','<<e.ventricle<<','<<e.rr<<','<<e.phase<<','
            <<e.ta<<','<<e.tv<<','<<e.pr<<','<<e.last_a<<','<<e.last_v<<','<<e.latched[0]<<','<<e.latched[1]<<','<<e.pressure_jump<<'\n';
        const auto s=m.stats();
        summary<<std::setprecision(17)<<"{\"seconds\":"<<seconds<<",\"control_hz\":"<<hz<<",\"rel\":"<<ctl.relative
            <<",\"accepted\":"<<s.accepted<<",\"rejected\":"<<s.rejected<<",\"newton_failures\":"<<s.newton_failures
            <<",\"newton_iterations\":"<<s.newton_iterations<<",\"switch_intervals\":"<<s.switches
            <<",\"control_updates\":"<<s.control_updates<<",\"atrial_events\":"<<s.atrial_events<<",\"ventricular_events\":"<<s.ventricular_events
            <<",\"min_dt_s\":"<<s.min_dt<<",\"max_dt_s\":"<<s.max_dt<<",\"max_local_estimate\":"<<s.max_defect
            <<",\"max_inventory_error_ml\":"<<s.mass_error<<",\"max_local_balance_ml\":"<<s.local_error
            <<",\"max_heart_reset_pressure_jump_mmHg\":"<<s.latch_pressure_jump<<",\"max_heart_reset_volume_jump_ml\":"<<s.latch_volume_jump
            <<",\"max_venous_remap_error_mmHg\":"<<s.remap_error<<",\"initial_volume_ml\":"<<m.initial_volume()
            <<",\"final_loss_ml\":"<<m.loss()<<"}\n";
        if(!f||!ev||!summary)throw std::runtime_error("Output failure");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
