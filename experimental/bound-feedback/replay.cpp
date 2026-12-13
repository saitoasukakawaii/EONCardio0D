#include <eoncardio0d/experimental/bound_feedback.hpp>
#include <yaml-cpp/yaml.h>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <filesystem>
#include <string>
namespace bf=eon::cardio::experimental::bound_feedback;
namespace fs=std::filesystem;
void fields(const YAML::Node& n,std::initializer_list<const char*> keys){
    if(!n.IsMap())throw std::invalid_argument("Expected mapping");
    std::set<std::string> seen;
    for(const auto& x:n){
        const auto k=x.first.as<std::string>();
        if(!seen.insert(k).second||std::find(keys.begin(),keys.end(),k)==keys.end())
            throw std::invalid_argument("Unknown or duplicate key: "+k);
    }
}
double num(const YAML::Node& n){
    const double x=n.as<double>();if(!std::isfinite(x))throw std::invalid_argument("Nonfinite value");return x;
}
bf::Kind kind(const std::string& s){
    if(s=="heart_rate")return bf::Kind::heart_rate;
    if(s=="resistance_scale")return bf::Kind::resistance_scale;
    if(s=="elastance_scale")return bf::Kind::elastance_scale;
    if(s=="unstressed_volume")return bf::Kind::unstressed_volume;
    throw std::invalid_argument("Unknown effector kind");
}
void row(std::ostream& f,const bf::Network& n){
    f<<n.state().time_s<<','<<n.hr()<<','<<n.phase()<<','<<n.stats().beats;
    for(double x:n.state().x)f<<','<<x;
    for(double x:n.transport())f<<','<<x;
    for(const auto& x:n.channels())f<<','<<x.filtered<<','<<x.observed<<','<<x.command<<','<<x.applied;
    f<<','<<n.inventory()<<','<<n.external_net()<<','<<n.inventory()-n.external_net()-n.initial_inventory()<<'\n';
}
int main(int argc,char** argv){
    try{
        if(argc!=4)throw std::invalid_argument("feedback-replay CASE.yaml OUT NEW_MAX_DT");
        const auto cfg=YAML::LoadFile(argv[1]);
        fields(cfg,{"network","feedback","duration_s","sample_hz"});
        const auto net=eon::cardio::parse_yaml(YAML::Dump(cfg["network"]));
        const auto f=cfg["feedback"];fields(f,{"control_dt","bindings"});
        bf::Controls controls;controls.control_dt=num(f["control_dt"]);controls.max_dt=std::stod(argv[3]);
        std::vector<bf::Binding> bindings;
        if(!f["bindings"].IsSequence())throw std::invalid_argument("bindings must be a sequence");
        for(const auto& b:f["bindings"]){
            fields(b,{"name","sensor","target","kind","setpoint","filter_tau","gain","tau","delay","lower","upper"});
            const auto name=b["name"].as<std::string>();
            if(name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")!=std::string::npos)
                throw std::invalid_argument("Use identifier for binding name");
            bindings.push_back({name,b["sensor"].as<std::string>(),b["target"].as<std::string>(),
                kind(b["kind"].as<std::string>()),num(b["setpoint"]),num(b["filter_tau"]),num(b["gain"]),
                num(b["tau"]),num(b["delay"]),num(b["lower"]),num(b["upper"])});
        }
        const int hz=cfg["sample_hz"].as<int>();const double duration=num(cfg["duration_s"]),count=duration*hz;
        if(!(hz>0&&hz<=2048&&duration>0&&duration<=120&&std::abs(count-std::round(count))<1e-9))
            throw std::invalid_argument("Invalid output grid");
        bf::Network n(net,std::move(bindings),controls);
        const fs::path out=argv[2];if(!fs::create_directory(out))throw std::invalid_argument("Output must be new");
        std::ofstream wave(out/"waveform.csv"),summary(out/"summary.json");
        wave<<std::setprecision(17)<<"time_s,hr,phase,beats";
        for(const auto& x:n.names()){
            if(x.find_first_of(",\"\r\n")!=std::string::npos)throw std::invalid_argument("Unsafe CSV identifier");
            wave<<','<<x;
        }
        for(const auto& b:net.branches)wave<<",I_"<<eon::cardio::experimental::canonical_branch(b.name);
        for(const auto& x:n.channels())for(const auto* suffix:{"filtered","observed","command","applied"})
            wave<<','<<x.name<<'_'<<suffix;
        wave<<",inventory_ml,external_ml,balance_ml\n";row(wave,n);
        for(int i=1;i<=static_cast<int>(std::llround(count));++i){n.advance(static_cast<double>(i)/hz);row(wave,n);}
        const auto s=n.stats();
        summary<<std::setprecision(17)<<"{\"steps\":"<<s.steps<<",\"control_ticks\":"<<s.ticks<<",\"beats\":"<<s.beats
            <<",\"max_inventory_error_ml\":"<<s.mass_error<<",\"max_local_balance_ml\":"<<s.local_error
            <<",\"max_remap_volume_error_ml\":"<<s.reset_volume_error<<",\"max_beat_pressure_jump_mmHg\":"<<s.beat_pressure_jump<<"}\n";
        if(!wave||!summary)throw std::runtime_error("Output failure");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
