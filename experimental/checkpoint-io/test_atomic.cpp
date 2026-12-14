#include <eoncardio0d/experimental/atomic_checkpoint.hpp>
#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace io=eon::cardio::experimental::checkpoint_io;
namespace fs=std::filesystem;
void require(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
int main(int argc,char** argv)try{
    if(argc!=2)throw std::invalid_argument("usage: test_atomic new_directory");
    const fs::path dir=argv[1];if(!fs::create_directory(dir))throw std::runtime_error("New directory required");
    const auto path=dir/"accepted state.chk";
    auto cfg=parse_yaml(R"YAML(hr: 60
modules:
 - {type: Pressure, name: S, P: 80}
 - {type: C, name: A, C: 2, Vinit: 10}
 - {type: R, name: feed, from: S, to: A, R: 3}
)YAML");
    const std::vector<HybridFeedbackBinding> b{
      {"h","S","heart_rate",HybridEffector::heart_rate,100,.1,.5,.5,.07,40,120},
      {"r","A","feed",HybridEffector::resistance_scale,30,.1,.01,.5,.03,.5,2}};
    HybridFeedbackControls ctl;ctl.control_dt=.025;ctl.max_dt=.005;
    auto direct=HybridFeedbackNetwork::with_effectors(cfg,b,ctl);
    auto resumed=HybridFeedbackNetwork::with_effectors(cfg,b,ctl);
    direct.advance(.37);
    io::save_network(path,direct);
    const auto old=io::read_complete(path);
    require(old==direct.checkpoint(),"Initial atomic publication");
    // Simulated interruption after staging/sync but before rename. The
    // public checkpoint must still be the complete earlier generation.
    {
        io::detail::Staging staging(path);
        staging.write_and_sync("unpublished next generation");
        require(io::read_complete(path)==old,"Staging overwrote old generation");
    }
    require(io::read_complete(path)==old,"Abandoned staging changed publication");
    // Failure before staging (serialization or validation) cannot replace
    // the accepted file. Never intentionally publish corrupt model data.
    bool failed=false;try{io::publish_atomic(path,"");}catch(const std::invalid_argument&){failed=true;}
    require(failed&&io::read_complete(path)==old,"Invalid write changed publication");
    io::restore_network(path,resumed);
    require(resumed.checkpoint()==old,"Disk restored wrong history");
    // Reconstruct/restore each generation while direct reference continues.
    std::size_t generations=1;
    for(double t:{.83,1.37,2.11,3.47,5.03,8.17,12.37}){
        direct.advance(t);resumed.advance(t);
        require(direct.checkpoint()==resumed.checkpoint(),"Resumed trajectory differs");
        io::save_network(path,resumed);++generations;
        auto next=HybridFeedbackNetwork::with_effectors(cfg,b,ctl);
        io::restore_network(path,next);
        require(next.checkpoint()==direct.checkpoint(),"Generation roundtrip");
        resumed.restore_checkpoint(next.checkpoint());
    }
    const auto final=io::read_complete(path);
    const auto bad=dir/"truncated.chk";
    io::publish_atomic(bad,final.substr(0,final.size()/2));
    failed=false;try{io::restore_network(bad,resumed);}catch(const std::exception&){failed=true;}
    require(failed&&resumed.checkpoint()==final,"Malformed restore changed state");
    failed=false;try{io::publish_atomic(dir/"missing"/"state.chk",final);}catch(const std::exception&){failed=true;}
    require(failed&&io::read_complete(path)==final,"Missing directory write changed accepted file");
    // A serialization exception must happen before replacement.
    struct BadNetwork{std::string checkpoint()const{throw std::runtime_error("serialization error");}};
    failed=false;try{io::save_network(path,BadNetwork{});}catch(const std::runtime_error&){failed=true;}
    require(failed&&io::read_complete(path)==final,"Failed serialization replaced state");
    for(const auto& entry:fs::directory_iterator(dir))
        require(entry.path().extension()!=".tmp","Staging leak after normal failure");
    std::cout<<"EON_ATOMIC_CHECKPOINT generations "<<generations<<" final_s "<<direct.time_s()
             <<" bytes "<<final.size()<<" mass "<<direct.stats().mass_error<<'\n';
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
