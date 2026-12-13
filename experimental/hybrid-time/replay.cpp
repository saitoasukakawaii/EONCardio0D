#include <eoncardio0d/experimental/hybrid_time.hpp>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
using namespace eon::cardio;
using namespace eon::cardio::experimental;
namespace fs=std::filesystem;
int main(int argc,char** argv){
    try{
        if(argc!=7)throw std::invalid_argument("hybrid-time-replay CASE OUT fixed|adaptive STEPS_PER_BEAT BEATS REL_TOL");
        const auto cfg=load_config(argv[1]);const std::string mode=argv[3];
        if(mode!="fixed"&&mode!="adaptive")throw std::invalid_argument("Unknown scheme");
        const int steps=std::stoi(argv[4]),beats=std::stoi(argv[5]);
        if(steps<2||steps>100000||beats<1||beats>120)throw std::invalid_argument("Invalid grid");
        const double T=60/cfg.hr,dt=T/steps;
        TimeControls c;c.adaptive=mode=="adaptive";c.initial_dt=dt;c.max_dt=c.adaptive?dt:dt;c.relative=std::stod(argv[6]);c.absolute_factor=c.relative*.01;
        HybridNetwork net(cfg);HybridTimeIntegrator time(net,net.initial(),c);
        const fs::path out=argv[2];if(!fs::create_directory(out))throw std::runtime_error("Output must be new");
        std::ofstream wave(out/"waveform.csv"),events(out/"events.csv");
        wave<<std::setprecision(17)<<"phase_s";for(const auto& n:net.names())wave<<','<<n;wave<<'\n';
        events<<std::setprecision(17)<<"branch,kind,time_s,lo_s,hi_s,before,after\n";
        Vector qnet(cfg.branches.size()),qf=qnet,qr=qnet;
        std::vector<Vector> prev,beat;double err=0;
        for(int k=0;k<beats;++k){
            qnet.assign(qnet.size(),0);qf=qr=qnet;beat.clear();
            for(int i=1;i<=steps;++i){
                const double t=(static_cast<double>(k)*steps+i)*dt;
                auto z=time.advance(t);
                for(std::size_t j=0;j<qnet.size();++j){qnet[j]+=z.net_ml[j];qf[j]+=z.forward_ml[j];qr[j]+=z.reverse_ml[j];}
                for(const auto& e:z.events)events<<e.branch<<','<<e.kind<<','<<e.t<<','<<e.lo<<','<<e.hi<<','<<e.before<<','<<e.after<<'\n';
                beat.push_back(z.state.value.x);
                if(k==beats-1){wave<<i*dt;for(double x:z.state.value.x)wave<<','<<x;wave<<'\n';}
            }
            if(!prev.empty()){
                err=0;
                for(std::size_t j=0;j<net.names().size();++j)if(net.names()[j]!="external_net_ml"){
                    double norm=cfg.relative_l2?0.:1.,diff=0;
                    for(std::size_t i=0;i<beat.size();++i){
                        if(cfg.relative_l2){norm=std::hypot(norm,beat[i][j]);diff=std::hypot(diff,beat[i][j]-prev[i][j]);}
                        else {norm=std::max(norm,std::abs(beat[i][j]));diff=std::max(diff,std::abs(beat[i][j]-prev[i][j]));}
                    }
                    err=std::max(err,diff/std::max(norm,1e-12));
                }
            }
            prev=beat;
        }
        const auto s=time.stats();
        std::ofstream tr(out/"transport.csv"),summary(out/"summary.json");
        tr<<std::setprecision(17)<<"branch,net_ml,forward_ml,reverse_ml\n";
        for(std::size_t j=0;j<qnet.size();++j)tr<<cfg.branches[j].name<<','<<qnet[j]<<','<<qf[j]<<','<<qr[j]<<'\n';
        summary<<std::setprecision(17)<<"{\"beats\":"<<beats<<",\"steps_per_beat\":"<<steps<<",\"mode\":\""<<mode<<"\",\"beat_error\":"<<err
            <<",\"periodic\":"<<(beats>1&&err<cfg.tol?"true":"false")<<",\"attempts\":"<<s.attempts<<",\"rejected\":"<<s.rejected
            <<",\"be\":"<<s.be<<",\"bdf2\":"<<s.bdf2<<",\"restarts\":"<<s.restarts<<",\"events\":"<<s.event_count
            <<",\"zero_area_be\":"<<s.zero_area_be<<",\"newton_failures\":"<<s.newton_failures
            <<",\"max_accepted_estimate\":"<<s.max_accepted_estimate<<",\"volume_drift_ml\":"<<s.max_inventory_drift
            <<",\"local_balance_ml\":"<<s.max_local_balance<<",\"min_dt_s\":"<<s.min_dt<<",\"max_dt_s\":"<<s.max_dt<<"}\n";
        if(!wave||!events||!tr||!summary)throw std::runtime_error("output failure");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
