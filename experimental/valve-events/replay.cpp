#include <eoncardio0d/experimental/valve_events.hpp>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio::experimental;
namespace fs=std::filesystem;
const char* name(ValveEventKind k){
    switch(k){
    case ValveEventKind::lower_impact:return "lower_impact";
    case ValveEventKind::upper_impact:return "upper_impact";
    case ValveEventKind::lower_release:return "lower_release";
    case ValveEventKind::upper_release:return "upper_release";
    }
    throw std::runtime_error("Unknown event");
}
int main(int argc,char** argv){
    try{
        if(argc!=2)throw std::invalid_argument("Expected new output directory");
        const fs::path out=argv[1];if(!fs::create_directory(out))throw std::invalid_argument("Output exists");
        std::ofstream wave(out/"native.csv"),events(out/"events.csv");
        if(!wave||!events)throw std::runtime_error("Cannot open output");
        wave<<std::setprecision(17)<<"time_s,angle_rad,omega_rad_s,Q_ml_s,forward_ml,reverse_ml,net_ml\n";
        events<<std::setprecision(17)<<"kind,time_s,left_s,right_s,angle_rad,omega_before,omega_after\n";
        static constexpr double pi=3.14159265358979323846;
        KSLeafletParameters p;p.min_angle=5*pi/180;
        p.max_angle=p.reference_angle=75*pi/180;
        auto dp=[](double t){return 8*std::sin(2*pi*(t-.125));};
        const auto m=make_ks_leaflet(p,dp);
        auto s=initial_contact(m,0,p.min_angle,0);
        std::size_t count=0;
        const auto sample=[&](){wave<<s.time_s<<','<<s.angle<<','<<s.omega<<','<<m.flow(s.time_s,s.angle,s.omega)<<','<<s.forward_ml<<','<<s.reverse_ml<<','<<s.net_ml()<<'\n';};
        sample();
        for(int i=1;i<=2000;++i){
            const auto a=advance_contact(m,s,.001*i);
            for(const auto& e:a.events){
                events<<name(e.kind)<<','<<e.time_s<<','<<e.bracket_left_s<<','<<e.bracket_right_s<<','<<e.angle<<','<<e.omega_before<<','<<e.omega_after<<'\n';
                ++count;
            }
            s=a.state;sample();
        }
        wave.close();events.close();if(!wave||!events)throw std::runtime_error("Write failure");
        std::cout<<"Prescribed-gradient KS leaflet: "<<count<<" events; forward "<<s.forward_ml<<" reverse "<<s.reverse_ml<<" mL\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
