#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
namespace fs=std::filesystem;
using namespace eon::cardio;
using namespace eon::cardio::experimental;
int main(int argc,char** argv){
    try{
        if(argc!=3)throw std::invalid_argument("hybrid-replay CASE.yaml NEW_OUTPUT_DIR");
        const auto cfg=load_config(argv[1]);const fs::path out=argv[2];
        if(cfg.steps_per_cycle<2||cfg.min_cycles<2||cfg.max_cycles<cfg.min_cycles||
           cfg.max_cycles>200||cfg.steps_per_cycle>100000||!(cfg.tol>0&&cfg.tol<1))
            throw std::invalid_argument("Invalid replay controls");
        HybridNetwork net(cfg);auto s=net.initial();
        if(!fs::create_directory(out))throw std::runtime_error("Output must be new directory");
        std::ofstream events(out/"events.csv");if(!events)throw std::runtime_error("events");
        events<<std::setprecision(17)<<"branch,kind,time_s,lo_s,hi_s,omega_before,omega_after\n";
        const double dt=60/cfg.hr/cfg.steps_per_cycle,initial=net.inventory(s);
        std::vector<Vector> old,beat(static_cast<std::size_t>(cfg.steps_per_cycle));
        Vector qnet(cfg.branches.size()),qf=qnet,qr=qnet;
        double drift=0,err=0,max_residual=0;
        int cycles=0,streak=0;std::size_t event_count=0,substeps=0;
        for(int cycle=0;cycle<cfg.max_cycles;++cycle){
            std::fill(qnet.begin(),qnet.end(),0);std::fill(qf.begin(),qf.end(),0);std::fill(qr.begin(),qr.end(),0);
            for(int i=0;i<cfg.steps_per_cycle;++i){
                const auto tick=static_cast<double>(cycle)*cfg.steps_per_cycle+i+1;
                const auto step=net.advance(s,tick*dt);
                s=step.state;beat[static_cast<std::size_t>(i)]=s.value.x;
                for(std::size_t j=0;j<qnet.size();++j){qnet[j]+=step.net_ml[j];qf[j]+=step.forward_ml[j];qr[j]+=step.reverse_ml[j];}
                for(const auto& e:step.events){
                    events<<e.branch<<','<<e.kind<<','<<e.t<<','<<e.lo<<','<<e.hi<<','<<e.before<<','<<e.after<<'\n';
                    ++event_count;
                }
                substeps+=step.substeps;max_residual=std::max(max_residual,step.scaled_error);
                drift=std::max(drift,std::abs(net.invariant(s)-initial));
            }
            cycles=cycle+1;
            if(!old.empty()){
                err=0;
                for(std::size_t j=0;j<net.names().size();++j){
                    if(net.names()[j]=="external_net_ml")continue;
                    double delta=0,scale=cfg.relative_l2?0.:1.;
                    for(std::size_t i=0;i<beat.size();++i){
                        if(cfg.relative_l2){delta=std::hypot(delta,beat[i][j]-old[i][j]);scale=std::hypot(scale,beat[i][j]);}
                        else {delta=std::max(delta,std::abs(beat[i][j]-old[i][j]));scale=std::max(scale,std::abs(beat[i][j]));}
                    }
                    err=std::max(err,delta/std::max(scale,1e-12));
                }
                streak=err<cfg.tol?streak+1:0;
            }
            old=beat;
            if(cycles>=cfg.min_cycles&&streak>=cfg.stable_cycles)break;
        }
        const bool converged=streak>=cfg.stable_cycles&&cycles>=cfg.min_cycles;
        std::ofstream wave(out/"waveform.csv"),transport(out/"transport.csv"),summary(out/"summary.json");
        if(!wave||!transport||!summary)throw std::runtime_error("result outputs");
        wave<<std::setprecision(17)<<"phase_s";for(const auto& n:net.names())wave<<','<<n;wave<<'\n';
        for(std::size_t i=0;i<beat.size();++i){
            wave<<static_cast<double>(i+1)*dt;
            for(double z:beat[i])wave<<','<<z;
            wave<<'\n';
        }
        transport<<std::setprecision(17)<<"branch,net_ml,forward_ml,reverse_ml\n";
        for(std::size_t j=0;j<qnet.size();++j)
            transport<<cfg.branches[j].name<<','<<qnet[j]<<','<<qf[j]<<','<<qr[j]<<'\n';
        summary<<std::setprecision(17)<<"{\"cycles\":"<<cycles<<",\"converged\":"<<(converged?"true":"false")
            <<",\"beat_error\":"<<err<<",\"dt_s\":"<<dt<<",\"volume_initial_ml\":"<<initial
            <<",\"volume_max_drift_ml\":"<<drift<<",\"max_scaled_residual\":"<<max_residual
            <<",\"event_count\":"<<event_count<<",\"accepted_substeps\":"<<substeps<<"}\n";
        summary.close();wave.close();transport.close();events.close();
        if(!summary||!wave||!transport||!events)throw std::runtime_error("write failure");
        std::cout<<"Hybrid BE replay cycles="<<cycles<<" convergence="<<converged<<" mass="<<drift<<'\n';
        return converged?0:2;
    }catch(const std::exception& e){std::cerr<<"hybrid-replay: "<<e.what()<<'\n';return 1;}
}
