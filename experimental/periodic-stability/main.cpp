#include <eoncardio0d/experimental/periodic_stability.hpp>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <locale>
#include <charconv>

namespace fs=std::filesystem;
namespace ex=eon::cardio::experimental;
void quote(std::ostream& s,const std::string& name){
    s<<'"';for(char c:name){if(c=='"')s<<'"';s<<c;}s<<'"';
}
int main(int argc,char** argv)try{
    if(argc!=4)throw std::invalid_argument("usage: eon-periodic-stability CASE STEPS NEW_DIR");
    std::size_t steps=0;const std::string arg=argv[2];
    const auto parsed=std::from_chars(arg.data(),arg.data()+arg.size(),steps);
    if(parsed.ec!=std::errc{}||parsed.ptr!=arg.data()+arg.size())throw std::invalid_argument("Invalid step count");
    const auto r=ex::affine_periodic_stability(eon::cardio::load_config(argv[1]),steps);
    const fs::path dir=argv[3];if(!fs::create_directory(dir))throw std::invalid_argument("Output directory must be new");
    std::ofstream matrix(dir/"monodromy.csv"),states(dir/"states.csv");
    for(auto* s:{&matrix,&states}){s->imbue(std::locale::classic());*s<<std::setprecision(17);}
    matrix<<"coordinate";for(const auto& n:r.coordinates){matrix<<',';quote(matrix,n);}matrix<<'\n';
    for(std::size_t i=0;i<r.coordinates.size();++i){
        quote(matrix,r.coordinates[i]);for(double x:r.monodromy[i])matrix<<','<<x;matrix<<'\n';
    }
    states<<"coordinate,initial,returned,periodic_initial,periodic_returned\n";
    for(std::size_t i=0;i<r.coordinates.size();++i){
        quote(states,r.coordinates[i]);states<<','<<r.initial[i]<<','<<r.returned[i]<<',';
        if(r.fixed_point_verified)states<<r.periodic_initial[i]<<','<<r.periodic_returned[i];
        else states<<',';
        states<<'\n';
    }
    matrix.close();states.close();if(!matrix||!states)throw std::runtime_error("Cannot write stability output");
    std::ofstream meta(dir/"summary.tmp");meta.imbue(std::locale::classic());meta<<std::setprecision(17)
      <<"{\"schema_version\":1,\"method\":\"fixed_grid_affine_be\",\"fixed_point_verified\":"
      <<(r.fixed_point_verified?"true":"false")<<",\"period_s\":"<<r.period_s
      <<",\"steps\":"<<r.steps<<",\"physical_dimension\":"<<r.coordinates.size()
      <<",\"removed_inventory_modes\":"<<r.removed_inventory_modes<<",\"return_error\":"<<r.return_error
      <<",\"inventory_error_ml\":"<<r.inventory_error_ml
      <<",\"tangent_inventory_error\":"<<r.tangent_inventory_error<<"}\n";
    meta.close();if(!meta)throw std::runtime_error("Cannot write stability summary");
    fs::rename(dir/"summary.tmp",dir/"summary.json");return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
