#include <eoncardio0d/experimental/heldt_reflex.hpp>
#include <fstream>
#include <iomanip>
#include <iostream>
using namespace eon::cardio::experimental;
int main(int argc,char** argv){
    try{
        if(argc!=2)throw std::invalid_argument("Usage: heldt-reflex parameters.txt");
        std::ifstream f(argv[1]);HeldtReflex::Parameters p{};
        for(std::size_t i=0;i<p.size();++i){
            std::size_t index;if(!(f>>index>>p[i])||index!=i)throw std::runtime_error("Invalid parameter table");
        }
        HeldtReflex model(p),untouched(p);
        std::cout<<std::setprecision(17)<<"time_s,hr,sense,C_RV,C_LV,R0,R1,R2,R3,V00,V01,V02,V03,P0,P1,P2,P3\n";
        HeldtReflex::Input x{};int ar,cp;
        while(std::cin>>x.time_s>>x.dt_s>>x.arterial>>x.atrial>>x.thoracic>>x.carotid_offset
              >>x.venous[0]>>x.venous[1]>>x.venous[2]>>x.venous[3]
              >>x.extravascular[0]>>x.extravascular[1]>>ar>>cp){
            x.arterial_on=ar!=0;x.cardiopulmonary_on=cp!=0;
            auto out=model.advance(x);
            std::cout<<x.time_s<<','<<out.hr<<','<<out.arterial_signal;
            for(double v:out.compliance)std::cout<<','<<v;
            for(double v:out.resistance)std::cout<<','<<v;
            for(double v:out.unstressed)std::cout<<','<<v;
            for(double v:out.pressure)std::cout<<','<<v;
            std::cout<<'\n';
        }
        if(!std::cin.eof()||!std::cout||untouched.time()!=0)throw std::runtime_error("Input or instance state");
        // Rejected samples must not mutate the instance clock/history.
        const double time=model.time();bool rejected=false;
        try{(void)model.advance(x);}catch(const std::invalid_argument&){rejected=true;}
        if(!rejected||model.time()!=time)throw std::runtime_error("Reflex rejected sample mutation");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
