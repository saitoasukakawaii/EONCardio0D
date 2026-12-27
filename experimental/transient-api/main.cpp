#include <eoncardio0d/experimental/transient_session.hpp>
#include <eoncardio0d/experimental/periodic_session.hpp>
#include <optional>
#include <yaml-cpp/yaml.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <sstream>
#include <charconv>
namespace api=eon::cardio::experimental::transient;
namespace ex=eon::cardio::experimental;
namespace cv=ex::cvsim21;
namespace bf=ex::bound_feedback;
namespace fs=std::filesystem;

void fields(const YAML::Node& n,std::initializer_list<const char*> allowed){
    if(!n.IsMap())throw std::invalid_argument("Expected mapping");
    std::set<std::string> seen;
    for(const auto& kv:n){
        if(!kv.first.IsScalar())throw std::invalid_argument("Non-scalar key");
        auto k=kv.first.Scalar();
        if(!seen.insert(k).second||std::find(allowed.begin(),allowed.end(),k)==allowed.end())
            throw std::invalid_argument("Duplicate or unknown field: "+k);
    }
}
// Bound expanded YAML structure as well as raw bytes. In particular a
// cyclic alias or repeated alias expansion must not reach YAML::Dump.
void check_tree(const YAML::Node& n,unsigned depth,std::size_t& count){
    if(depth>32||++count>50000)throw std::invalid_argument("Case tree exceeds structural limits");
    if(n.IsMap()){
        std::set<std::string> seen;
        for(const auto& kv:n){
            if(!kv.first.IsScalar()||!seen.insert(kv.first.Scalar()).second)
                throw std::invalid_argument("Non-scalar or duplicate mapping key");
            check_tree(kv.second,depth+1,count);
        }
    }else if(n.IsSequence()){
        for(const auto& v:n)check_tree(v,depth+1,count);
    }else if(!n.IsScalar()&&!n.IsNull()){
        throw std::invalid_argument("Unsupported YAML node");
    }
}
std::string str(const YAML::Node& n){
    if(!n.IsScalar()||n.Scalar().empty())throw std::invalid_argument("Required scalar");
    return n.Scalar();
}
double num(const YAML::Node& n){
    auto s=str(n);std::size_t pos=0;double x=std::stod(s,&pos);
    if(pos!=s.size()||!std::isfinite(x))throw std::invalid_argument("Expected finite number");
    return x;
}
double val(const YAML::Node& n,const char* k,double fallback){return n[k]?num(n[k]):fallback;}
unsigned integer(const YAML::Node& n,unsigned max){
    auto s=str(n);unsigned x=0;auto z=std::from_chars(s.data(),s.data()+s.size(),x);
    if(z.ec!=std::errc{}||z.ptr!=s.data()+s.size()||x==0||x>max)
        throw std::invalid_argument("Expected positive integer within limit");
    return x;
}
bool flag(const YAML::Node& n){
    auto s=str(n);if(s=="true")return true;if(s=="false")return false;
    throw std::invalid_argument("Expected true/false");
}
template<std::size_t N>std::array<double,N> array(const YAML::Node& n){
    if(!n.IsSequence()||n.size()!=N)throw std::invalid_argument("Wrong parameter vector length");
    std::array<double,N> x{};
    for(std::size_t i=0;i<N;++i)x[i]=num(n[i]);
    return x;
}
bf::Kind feedback_kind(const std::string& s){
    if(s=="heart_rate")return bf::Kind::heart_rate;
    if(s=="resistance_scale")return bf::Kind::resistance_scale;
    if(s=="elastance_scale")return bf::Kind::elastance_scale;
    if(s=="unstressed_volume")return bf::Kind::unstressed_volume;
    throw std::invalid_argument("Unknown feedback effector kind: "+s);
}
struct Request{std::unique_ptr<api::Session> session;double duration;unsigned hz;std::optional<api::PeriodicControls> periodic{};};
Request load(const fs::path& file){
    // Native paths and bounded read; no external references or file fetches.
    std::ifstream in(file,std::ios::binary);if(!in)throw std::runtime_error("Cannot open case");
    std::string s;char buf[8192];
    while(in){in.read(buf,sizeof buf);s.append(buf,static_cast<std::size_t>(in.gcount()));
        if(s.size()>1024*1024)throw std::invalid_argument("Case exceeds 1 MiB");}
    if(!in.eof())throw std::runtime_error("Cannot read case");
    const auto docs=YAML::LoadAll(s);if(docs.size()!=1)throw std::invalid_argument("Expected exactly one document");
    const auto cfg=docs.front();std::size_t count=0;check_tree(cfg,0,count);fields(cfg,{"schema_version","backend","duration_s","sample_hz","controls","model","periodic"});
    if(integer(cfg["schema_version"],1)!=1)throw std::invalid_argument("Unsupported schema");
    const auto backend=str(cfg["backend"]);
    std::optional<api::PeriodicControls> periodic;
    double duration=0.;unsigned hz=0;
    if(cfg["periodic"]){
        if((backend!="hybrid_bdf"&&backend!="hybrid_feedback_be"&&backend!="hybrid_feedback_bdf")||
           cfg["duration_s"]||cfg["sample_hz"])
            throw std::invalid_argument("Periodic requests require fixed-HR Hybrid and no transient duration/sample rate");
        const auto p=cfg["periodic"];fields(p,{"samples_per_cycle","max_cycles","min_cycles","stable_cycles","relative","absolute","event_phase","max_orbit_beats"});
        api::PeriodicControls a;
        a.samples_per_cycle=integer(p["samples_per_cycle"],4096);a.max_cycles=integer(p["max_cycles"],1000);
        if(p["min_cycles"])a.min_cycles=integer(p["min_cycles"],1000);
        if(p["stable_cycles"])a.stable_cycles=integer(p["stable_cycles"],1000);
        a.relative=val(p,"relative",a.relative);a.absolute=val(p,"absolute",a.absolute);
        if(p["event_phase"])a.event_phase=flag(p["event_phase"]);
        if(p["max_orbit_beats"])a.max_orbit_beats=integer(p["max_orbit_beats"],16);
        periodic=a;
    }else{hz=integer(cfg["sample_hz"],2048);duration=num(cfg["duration_s"]);}
    const auto m=cfg["model"];const auto ctl=cfg["controls"];
    if(backend=="hybrid_bdf"){
        fields(ctl,{"adaptive","relative","absolute_factor","initial_dt","min_dt","max_dt"});
        ex::TimeControls c;c.adaptive=ctl["adaptive"]?flag(ctl["adaptive"]):true;
        c.relative=val(ctl,"relative",c.relative);c.absolute_factor=val(ctl,"absolute_factor",c.absolute_factor);
        c.initial_dt=val(ctl,"initial_dt",c.initial_dt);c.min_dt=val(ctl,"min_dt",c.min_dt);c.max_dt=val(ctl,"max_dt",c.max_dt);
        if(!m.IsMap())throw std::invalid_argument("Hybrid model requires standard EON network mapping");
        return {std::make_unique<api::HybridSession>(eon::cardio::parse_yaml(YAML::Dump(m)),c),duration,hz,periodic};
    }
    if(backend=="bound_feedback_be"||backend=="bound_feedback_trapezoid"){
        const bool adaptive=backend=="bound_feedback_trapezoid";
        if(adaptive)fields(ctl,{"control_dt","max_dt","min_dt","relative","absolute","attempt_budget"});
        else fields(ctl,{"control_dt","max_dt","attempt_budget"});
        fields(m,{"network","bindings"});
        if(!m["network"].IsMap()||!m["bindings"].IsSequence()||m["bindings"].size()>256)
            throw std::invalid_argument("Feedback model requires a network mapping and at most 256 bindings");
        bf::Controls c;
        c.control_dt=val(ctl,"control_dt",c.control_dt);c.max_dt=val(ctl,"max_dt",c.max_dt);
        if(adaptive){c.integration=bf::Integration::adaptive_trapezoid;c.min_dt=val(ctl,"min_dt",c.min_dt);
            c.relative=val(ctl,"relative",c.relative);c.absolute=val(ctl,"absolute",c.absolute);}
        if(ctl["attempt_budget"])c.attempt_budget=integer(ctl["attempt_budget"],2000000);
        std::vector<bf::Binding> bindings;
        for(const auto& b:m["bindings"]){
            fields(b,{"name","sensor","target","kind","setpoint","filter_tau","gain","tau","delay","lower","upper"});
            bindings.push_back({str(b["name"]),str(b["sensor"]),str(b["target"]),feedback_kind(str(b["kind"])),
                num(b["setpoint"]),num(b["filter_tau"]),num(b["gain"]),num(b["tau"]),num(b["delay"]),
                num(b["lower"]),num(b["upper"])});
        }
        return {std::make_unique<api::BoundFeedbackSession>(eon::cardio::parse_yaml(YAML::Dump(m["network"])),
            std::move(bindings),c),duration,hz};
    }
    if(backend=="hybrid_feedback_be"||backend=="hybrid_feedback_bdf"){
        const bool adaptive=backend=="hybrid_feedback_bdf";
        if(adaptive)fields(ctl,{"control_dt","max_dt","min_dt","relative","absolute_factor","root_tol","attempt_budget"});
        else fields(ctl,{"control_dt","max_dt","root_tol","attempt_budget"});
        fields(m,{"network","bindings"});
        if(!m["network"].IsMap()||!m["bindings"].IsSequence()||m["bindings"].size()>256)
            throw std::invalid_argument("Hybrid feedback requires a network and at most 256 bindings");
        ex::HybridFeedbackControls c;
        c.control_dt=val(ctl,"control_dt",c.control_dt);c.max_dt=val(ctl,"max_dt",c.max_dt);
        c.root_tol=val(ctl,"root_tol",c.root_tol);
        if(adaptive){c.adaptive=true;c.min_dt=val(ctl,"min_dt",c.min_dt);
            c.relative=val(ctl,"relative",c.relative);c.absolute_factor=val(ctl,"absolute_factor",c.absolute_factor);}
        if(ctl["attempt_budget"])c.attempt_budget=integer(ctl["attempt_budget"],2000000);
        std::vector<ex::HybridFeedbackBinding> bindings;
        for(const auto& b:m["bindings"]){
            fields(b,{"name","sensor","target","kind","setpoint","filter_tau","gain","tau","delay","lower","upper"});
            const auto kind=str(b["kind"]);ex::HybridEffector effector;
            if(kind=="resistance_scale")effector=ex::HybridEffector::resistance_scale;
            else if(kind=="elastance_scale")effector=ex::HybridEffector::elastance_scale;
            else if(kind=="unstressed_volume")effector=ex::HybridEffector::unstressed_volume;
            else if(kind=="heart_rate")effector=ex::HybridEffector::heart_rate;
            else throw std::invalid_argument("Hybrid feedback does not support this effector");
            bindings.push_back({str(b["name"]),str(b["sensor"]),str(b["target"]),effector,
                num(b["setpoint"]),num(b["filter_tau"]),num(b["gain"]),num(b["tau"]),num(b["delay"]),
                num(b["lower"]),num(b["upper"])});
        }
        return {std::make_unique<api::HybridFeedbackSession>(eon::cardio::parse_yaml(YAML::Dump(m["network"])),
            std::move(bindings),c),duration,hz,periodic};
    }
    if(backend=="cvsim21_events"){
        fields(ctl,{"relative","volume_atol","pressure_atol","control_hz","max_dt","min_dt"});
        fields(m,{"parameters","initial_pressure_mmHg","feedback","tilt"});
        const auto p=array<153>(m["parameters"]);const auto x=array<21>(m["initial_pressure_mmHg"]);
        cv::EventControls c;c.relative=val(ctl,"relative",c.relative);
        c.volume_atol=val(ctl,"volume_atol",c.relative*.05);c.pressure_atol=val(ctl,"pressure_atol",c.relative*.5);
        const auto control_hz=ctl["control_hz"]?integer(ctl["control_hz"],2048):256u;
        if((control_hz&(control_hz-1))||control_hz<16||hz>control_hz||control_hz%hz)
            throw std::invalid_argument("CVSim requires power-of-two control_hz >=16 and sample_hz dividing control_hz");
        c.control_dt=1./control_hz;c.max_dt=val(ctl,"max_dt",c.max_dt);c.min_dt=val(ctl,"min_dt",c.min_dt);
        const auto t=m["tilt"];fields(t,{"enabled","start_s","ramp_s","hold_s","angle_deg"});
        cv::TiltSchedule tilt;tilt.enabled=flag(t["enabled"]);tilt.start=val(t,"start_s",tilt.start);
        tilt.ramp=val(t,"ramp_s",tilt.ramp);tilt.hold=val(t,"hold_s",tilt.hold);tilt.angle_deg=val(t,"angle_deg",tilt.angle_deg);
        return {std::make_unique<api::CVSimSession>(p,x,tilt,flag(m["feedback"]),c),duration,hz};
    }
    throw std::invalid_argument("Unsupported backend "+backend);
}
void quote(std::ostream& f,const std::string& s){
    static constexpr char hex[]="0123456789abcdef";
    f<<'"';for(char c:s){
        const auto x=static_cast<unsigned char>(c);
        if(x=='"'||x=='\\')f<<'\\'<<static_cast<char>(x);
        else if(x<32)f<<"\\u00"<<hex[x>>4]<<hex[x&15];
        else f<<static_cast<char>(x);
    }f<<'"';
}
void csv(std::ostream& f,const std::string& s){
    f<<'"';for(char c:s){if(c=='"')f<<'"';f<<c;}f<<'"';
}
void metadata(std::ostream& f,const api::Session& s,const std::optional<api::PeriodicResult>& p){
    const auto a=s.statistics();
    f<<std::setprecision(17)<<"{\"schema_version\":1,\"backend\":";quote(f,s.backend());
    f<<",\"status\":";quote(f,p?"completed_periodic":"completed_transient");
    if(p)f<<",\"converged\":"<<(p->converged?"true":"false")<<",\"cycles\":"<<p->cycles
        <<",\"stable_cycles\":"<<p->stable_cycles<<",\"scaled_periodic_error\":"<<p->scaled_error
        <<",\"modes_match\":"<<(p->modes_match?"true":"false");
    if(p&&p->feedback_checked)f<<",\"feedback_history_match\":"<<(p->feedback_history_match?"true":"false")
        <<",\"feedback_scaled_error\":"<<p->feedback_scaled_error
        <<",\"events_match\":"<<(p->events_match?"true":"false");
    if(p&&p->event_phase)f<<",\"event_phase\":true,\"clock_match\":"<<(p->clock_match?"true":"false")
        <<",\"controller_ticks_match\":"<<(p->controller_ticks_match?"true":"false")
        <<",\"beat_period_s\":"<<p->beat_period_s<<",\"period_change_s\":"<<p->period_change_s
        <<",\"clock_scaled_error\":"<<p->clock_scaled_error
        <<",\"controller_ticks_per_cycle\":"<<p->controller_ticks_per_cycle
        <<",\"orbit_beats\":"<<p->orbit_beats<<",\"orbit_period_s\":"<<p->orbit_period_s
        <<",\"orbit_controller_ticks\":"<<p->orbit_controller_ticks;
    if(p&&p->event_phase){
        f<<",\"orbit_match_streaks\":[";
        for(std::size_t i=0;i<p->orbit_match_streaks.size();++i){if(i)f<<',';f<<p->orbit_match_streaks[i];}
        f<<']';
    }
    f<<",\"time_basis\":\"absolute_seconds\",\"initial_sample_included\":true"
     <<",\"duration_s\":"<<s.sample().time_s<<",\"initial_inventory_ml\":"<<a.initial_inventory_ml
     <<",\"final_inventory_ml\":"<<a.inventory_ml<<",\"external_net_ml\":"<<a.external_net_ml
     <<",\"max_balance_error_ml\":"<<a.max_balance_error_ml<<",\"accepted_steps\":"<<a.accepted
     <<",\"rejected_steps\":"<<a.rejected<<",\"event_count\":"<<a.events<<",\"nodes\":[";
    for(std::size_t i=0;i<s.nodes().size();++i){if(i)f<<',';const auto& n=s.nodes()[i];
        f<<"{\"name\":";quote(f,n.name);f<<",\"kind\":";quote(f,n.kind);f<<'}';}
    f<<"],\"branches\":[";
    for(std::size_t i=0;i<s.branches().size();++i){if(i)f<<',';const auto& b=s.branches()[i];
        f<<"{\"name\":";quote(f,b.name);f<<",\"from\":";quote(f,b.from);f<<",\"to\":";quote(f,b.to);f<<'}';}
    f<<"],\"channels\":[{\"name\":\"time_s\",\"unit\":\"s\"}";
    for(const auto& c:s.channels()){f<<",{\"name\":";quote(f,c.name);f<<",\"unit\":";quote(f,c.unit);f<<'}';}
    f<<"]}\n";
}
std::string arg(const fs::path::value_type* x){return fs::path(x).u8string();}
int run_cli(int argc,fs::path::value_type** argv){
    if(argc<4||arg(argv[2])!="--out"||(argc!=4&&argc!=6))
        throw std::invalid_argument("Usage: eon-transient CASE.yaml|json --out NEW_DIR [--duration SECONDS]");
    auto request=load(fs::path(argv[1]));
    if(argc==6){
        if(arg(argv[4])!="--duration"||request.periodic)throw std::invalid_argument("Duration override only for transient mode");
        request.duration=num(YAML::Node(arg(argv[5])));
    }
    auto& s=*request.session;const fs::path out=argv[3];
    if(!fs::create_directory(out))throw std::invalid_argument("Output must be a new directory");
    // The directory is ours. Publish completion metadata only after all
    // outputs close successfully; failed runs cannot masquerade as results.
    std::ofstream f(out/"waveform.csv"),ev(out/"events.csv");
    if(!f||!ev)throw std::runtime_error("Cannot open outputs");
    f<<std::setprecision(17)<<"time_s";for(const auto& c:s.channels()){f<<',';csv(f,c.name);}f<<'\n';
    const api::Sink sink=[&](const api::Snapshot& x){
        f<<x.time_s;for(double a:x.values)f<<','<<a;f<<'\n';if(!f)throw std::runtime_error("Waveform write failed");
    };
    std::optional<api::PeriodicResult> periodic;
    if(request.periodic){
        if(auto* h=dynamic_cast<api::HybridFeedbackSession*>(&s)){
            if(request.periodic->event_phase)periodic=api::run_event_periodic(*h,*request.periodic,sink);
            else periodic=api::run_periodic(*h,*request.periodic,sink);
        }else periodic=api::run_periodic(dynamic_cast<api::HybridSession&>(s),*request.periodic,sink);
    }else api::run(s,request.duration,request.hz,sink);
    ev<<std::setprecision(17)<<"time_s,subject,kind\n";
    for(const auto& e:s.events()){ev<<e.time_s<<',';csv(ev,e.subject);ev<<',';csv(ev,e.kind);ev<<'\n';}
    f.close();ev.close();if(!f||!ev)throw std::runtime_error("Output write failed");
    const auto st=s.statistics();if(st.max_balance_error_ml>1e-7)throw std::runtime_error("Conservation audit");
    std::ofstream meta(out/"summary.tmp");metadata(meta,s,periodic);meta.close();
    if(!meta)throw std::runtime_error("Summary write failed");
    fs::rename(out/"summary.tmp",out/"summary.json");metadata(std::cout,s,periodic);
    return 0;
}
#ifdef _WIN32
int wmain(int argc,wchar_t** argv){
#else
int main(int argc,char** argv){
#endif
    try{return run_cli(argc,argv);}catch(const std::exception& e){std::cerr<<"eon-transient: "<<e.what()<<'\n';return 1;}
}
