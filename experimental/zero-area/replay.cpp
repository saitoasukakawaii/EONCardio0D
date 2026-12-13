#include <eoncardio0d/experimental/area_endpoint.hpp>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
int main(int argc,char** argv){
    try{
        if(argc!=2)throw std::invalid_argument("substeps");
        const int n=std::stoi(argv[1]);
        if(n!=64&&n!=128)throw std::invalid_argument("expected 64 or 128");
        std::cout<<std::setprecision(17)<<"case,pixel,time_s,dp_mmHg,fig4_cm2,eon_cm2,flow_ml_s,exact_cm2\n";
        std::string line,group;
        if(!std::getline(std::cin,line)||line.substr(0,line.find('\r'))!="case,pixel,dp_mmHg,area_cm2")
            throw std::runtime_error("header");
        MynardValve v{6.8,0,1,.012,.012,1.06,0};
        double z=0,q=0,previous=0,exact=0;
        int start=0,last=0;
        while(std::getline(std::cin,line)){
            std::replace(line.begin(),line.end(),',',' ');
            std::istringstream in(line);
            std::string name;int pixel;double dp,ref;
            if(!(in>>name>>pixel>>dp>>ref)||!std::isfinite(dp)||!std::isfinite(ref))throw std::runtime_error("input row");
            if(group!=name){
                if(name!="normal"&&name!="mild"&&name!="severe")throw std::runtime_error("unknown case");
                group=name;start=pixel;z=q=exact=0;
                v.amax=6.8*(name=="normal"?1.:name=="mild"?.5:.15);
                v.kvo=v.kvc=name=="normal"?.012:name=="mild"?.001:.0002;
            }else{
                if(pixel!=last+2)throw std::runtime_error("missing pixel");
                const double h=(2*.2/148.)/n;
                for(int i=0;i<n;++i){
                    const double p=previous+(dp-previous)*((i+.5)/n);
                    const auto a=area_endpoint(v,z,q,p,h);
                    z=a.opening;q=a.flow;
                    const double target=p>=0?1.:0.;
                    exact=target+(exact-target)*std::exp(-std::abs(p)*1333.22*v.kvo*h);
                }
            }
            std::cout<<name<<','<<pixel<<','<<(pixel-start)*.2/148.<<','<<dp<<','<<ref<<','<<v.amax*z<<','<<q<<','<<v.amax*exact<<'\n';
            previous=dp;last=pixel;
        }
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
