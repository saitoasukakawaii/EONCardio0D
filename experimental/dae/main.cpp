#include <eoncardio0d/experimental/config_adapter.hpp>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <system_error>

namespace {
namespace fs=std::filesystem;
using namespace eon::cardio;
using namespace eon::cardio::experimental;
std::string narrow(const fs::path::value_type* v){return fs::path(v).u8string();}
void field(std::ostream& out,const std::string& x){
    out<<'"';for(char c:x){if(c=='"')out<<'"';out<<c;}out<<'"';
}
int run(int argc,fs::path::value_type** argv){
    if(argc<2||narrow(argv[1])=="--help"){
        std::cout<<"eon-cardio0d-dae CASE.yaml|CASE.json --duration SECONDS --steps N --out NEW_DIR [--method be|bdf2]\n"
                   "Experimental fixed-time transient only. Existing Config integrator and periodic stopping settings are NOT used.\n";
        return argc<2?1:0;
    }
    const fs::path input=argv[1];fs::path output;
    double duration=0;std::size_t steps=0;Scheme method=Scheme::bdf2;
    for(int i=2;i<argc;++i){
        const auto key=narrow(argv[i]);
        if(i+1==argc)throw std::invalid_argument("Missing option value: "+key);
        ++i;
        if(key=="--out")output=argv[i];
        else if(key=="--method"){
            const auto x=narrow(argv[i]);if(x=="be")method=Scheme::backward_euler;
            else if(x=="bdf2")method=Scheme::bdf2;
            else throw std::invalid_argument("Unknown experimental method");
        } else if(key=="--duration"){
            const auto x=narrow(argv[i]);std::size_t pos=0;duration=std::stod(x,&pos);
            if(pos!=x.size()||!std::isfinite(duration)||duration<=0)throw std::invalid_argument("Invalid duration");
        } else if(key=="--steps"){
            const auto x=narrow(argv[i]);std::size_t pos=0;
            if(x.empty()||x.front()=='-')throw std::invalid_argument("Invalid steps");
            const auto n=std::stoull(x,&pos);
            if(pos!=x.size()||n==0||n>2000000)throw std::invalid_argument("Invalid steps");
            steps=static_cast<std::size_t>(n);
        } else throw std::invalid_argument("Unknown option: "+key);
    }
    if(output.empty()||duration<=0||steps==0)throw std::invalid_argument("Explicit --duration, --steps and --out required");
    const auto cfg=load_config(input);
    const auto net=from_config(cfg); // reject unsupported model before creating output
    // Never overwrite prior calculation evidence or input files.
    if(!fs::create_directory(output))
        throw std::runtime_error("Output must be a new directory; create its parent first");
    const auto pending=output/"waveform.csv.partial",summary_tmp=output/"summary.json.partial";
    try {
        std::ofstream wave(pending);if(!wave)throw std::runtime_error("Cannot open waveform");
        wave<<std::setprecision(17)<<"time_s";
        for(const auto& name:net.names()){wave<<',';field(wave,name);}wave<<'\n';
        const auto stats=integrate_config(cfg,duration,steps,method,[&](const ImplicitState& x){
            wave<<x.time_s;for(double v:x.x)wave<<','<<v;wave<<'\n';
            if(!wave)throw std::runtime_error("Failed writing waveform");
        });
        wave.close();if(!wave)throw std::runtime_error("Failed closing waveform");
        std::ofstream summary(summary_tmp);
        summary<<std::setprecision(17)<<"{\n"
            <<"  \"experimental\": true,\n"
            <<"  \"periodic_claim\": false,\n"
            <<"  \"method\": \""<<(method==Scheme::bdf2?"bdf2":"backward_euler")<<"\",\n"
            <<"  \"duration_s\": "<<duration<<",\n  \"requested_steps\": "<<steps<<",\n"
            <<"  \"accepted_steps\": "<<stats.accepted_steps<<",\n"
            <<"  \"recovered_intervals\": "<<stats.recovered_intervals<<",\n"
            <<"  \"be_steps\": "<<stats.be_steps<<",\n  \"bdf2_steps\": "<<stats.bdf2_steps<<",\n"
            <<"  \"newton_iterations\": "<<stats.newton_iterations<<",\n"
            <<"  \"initial_inventory_ml\": "<<stats.initial_inventory_ml<<",\n"
            <<"  \"max_volume_residual_ml\": "<<stats.max_volume_residual_ml<<",\n"
            <<"  \"max_scaled_residual\": "<<stats.max_scaled_residual<<",\n"
            <<"  \"min_accepted_dt_s\": "<<stats.min_accepted_dt_s<<"\n}\n";
        summary.close();if(!summary)throw std::runtime_error("Failed closing summary");
        fs::rename(pending,output/"waveform.csv");
        fs::rename(summary_tmp,output/"summary.json");
        std::cout<<"Experimental DAE completed "<<stats.accepted_steps<<" accepted steps; mass residual "
                 <<stats.max_volume_residual_ml<<" mL\n";
    } catch(...) {
        std::error_code ec;
        fs::remove(pending,ec);fs::remove(summary_tmp,ec);
        fs::remove(output/"waveform.csv",ec);fs::remove(output/"summary.json",ec);
        // The empty/new directory is intentionally retained as a failed-run marker.
        throw;
    }
    return 0;
}
}
#ifdef _WIN32
int wmain(int argc,wchar_t** argv){
#else
int main(int argc,char** argv){
#endif
    try{return run(argc,argv);}
    catch(const std::exception& e){std::cerr<<"eon-cardio0d-dae: "<<e.what()<<'\n';return 1;}
}
