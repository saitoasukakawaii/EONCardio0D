#include <eoncardio0d/experimental/hybrid_network.hpp>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
namespace fs=std::filesystem;
using namespace eon::cardio;
using namespace eon::cardio::experimental;
int main(int argc,char** argv){
    try{
        if(argc!=5)throw std::invalid_argument("mechanics-replay CASE OUT STEPS_PER_BEAT BEATS");
        auto cfg=load_config(argv[1]);const int steps=std::stoi(argv[3]),beats=std::stoi(argv[4]);
        if(steps<2||steps>100000||beats<1||beats>120)throw std::invalid_argument("Invalid run length");
        const fs::path out=argv[2];
        if(!fs::create_directory(out))throw std::runtime_error("Output must be new");
        HybridNetwork net(cfg);auto s=net.initial();
        const auto initial=net.inventory(s),T=60/cfg.hr,dt=T/steps;
        std::ofstream wave(out/"waveform.csv"),events(out/"events.csv");
        if(!wave||!events)throw std::runtime_error("Cannot open raw output");
        wave<<std::setprecision(17)<<"phase_s";for(const auto& n:net.names())wave<<','<<n;wave<<'\n';
        events<<std::setprecision(17)<<"branch,kind,time_s,lo_s,hi_s,before,after\n";
        Vector lastnet(cfg.branches.size(),0),lastforward=lastnet,lastreverse=lastnet;
        double drift=0,local=0,mechanics=0,maxres=0,beat_error=0;
        std::size_t event_count=0,substeps=0;
        std::vector<Vector> last,prior;
        for(int beat=0;beat<beats;++beat){
            std::fill(lastnet.begin(),lastnet.end(),0);std::fill(lastforward.begin(),lastforward.end(),0);std::fill(lastreverse.begin(),lastreverse.end(),0);
            last.clear();last.reserve(static_cast<std::size_t>(steps));
            for(int i=1;i<=steps;++i){
                const double t=(static_cast<double>(beat)*steps+i)*dt;
                const auto a=net.advance(s,t);
                for(std::size_t j=0;j<cfg.branches.size();++j){
                    lastnet[j]+=a.net_ml[j];lastforward[j]+=a.forward_ml[j];lastreverse[j]+=a.reverse_ml[j];
                }
                for(const auto& n:cfg.nodes)if(n.activation!=Activation::pressure&&n.activation!=Activation::junction){
                    const auto v=net.dof("V_"+n.name);
                    double change=a.state.value.x[v]-s.value.x[v],transport=0;
                    for(std::size_t j=0;j<cfg.branches.size();++j){
                        const auto& b=cfg.branches[j];
                        transport+=((b.to==n.name?1.:0.)-(b.from==n.name?1.:0.))*a.net_ml[j];
                    }
                    for(const auto& d:cfg.diaphragms){
                        const auto x=net.dof("KG_m_"+d.name);
                        const double sweep=1e6*d.area*(a.state.value.x[x]-s.value.x[x]);
                        transport+=((d.ventricle==n.name?1.:0.)-(d.atrium==n.name?1.:0.))*sweep;
                    }
                    local=std::max(local,std::abs(change-transport));
                }
                for(const auto& d:cfg.diaphragms){
                    const auto x=net.dof("KG_m_"+d.name),w=net.dof("KG_m_s_"+d.name);
                    const double pa=a.state.value.x[net.dof("P_"+d.atrium)],pv=a.state.value.x[net.dof("P_"+d.ventricle)];
                    const auto E=[&](const std::string& n){for(const auto& c:cfg.nodes)if(c.name==n)return c.ep+c.ea*activation_function(c,cfg.hr)(t);throw std::logic_error("missing node");};
                    if(a.substeps==1){
                        const double f=d.mass*(a.state.value.x[w]-s.value.x[w])/dt-
                            d.ksta*E(d.atrium)+d.kstv*E(d.ventricle)-133.322*d.area*(pv-pa)+d.kf*a.state.value.x[w]+d.ke*a.state.value.x[x];
                        mechanics=std::max(mechanics,std::abs(f));
                    }
                }
                for(const auto& e:a.events){
                    if(!(e.lo<=e.t&&e.t<=e.hi&&e.hi-e.lo<=1.00001e-9))throw std::runtime_error("event bracket");
                    events<<e.branch<<','<<e.kind<<','<<e.t<<','<<e.lo<<','<<e.hi<<','<<e.before<<','<<e.after<<'\n';
                    ++event_count;
                }
                s=a.state;substeps+=a.substeps;maxres=std::max(maxres,a.scaled_error);
                drift=std::max(drift,std::abs(net.invariant(s)-initial));
                if(beat==beats-1){wave<<i*dt;for(double x:s.value.x)wave<<','<<x;wave<<'\n';}
                last.push_back(s.value.x);
            }
            if(!prior.empty()){
                beat_error=0;
                for(std::size_t j=0;j<net.names().size();++j){
                    if(net.names()[j]=="external_net_ml")continue;
                    double scale=1.,err=0.;
                    for(std::size_t i=0;i<last.size();++i){scale=std::max(scale,std::abs(last[i][j]));err=std::max(err,std::abs(last[i][j]-prior[i][j]));}
                    beat_error=std::max(beat_error,err/scale);
                }
            }
            prior=last;
        }
        std::ofstream tr(out/"transport.csv"),summary(out/"summary.json");
        tr<<std::setprecision(17)<<"branch,net_ml,forward_ml,reverse_ml\n";
        for(std::size_t j=0;j<cfg.branches.size();++j)tr<<cfg.branches[j].name<<','<<lastnet[j]<<','<<lastforward[j]<<','<<lastreverse[j]<<'\n';
        summary<<std::setprecision(17)<<"{\"beats\":"<<beats<<",\"steps_per_beat\":"<<steps<<",\"dt_s\":"<<dt
            <<",\"beat_error\":"<<beat_error<<",\"periodic\":"<<(beats>1&&beat_error<cfg.tol?"true":"false")
            <<",\"volume_initial_ml\":"<<initial<<",\"volume_drift_ml\":"<<drift<<",\"max_local_balance_ml\":"<<local
            <<",\"KG_single_substep_force_residual_N\":"<<mechanics<<",\"max_scaled_residual\":"<<maxres
            <<",\"events\":"<<event_count<<",\"accepted_substeps\":"<<substeps<<"}\n";
        if(!wave||!events||!tr||!summary||drift>1e-7||local>1e-8||mechanics>1e-6)
            throw std::runtime_error("Engineering ledger or output failure");
        return 0;
    }catch(const std::exception& e){std::cerr<<"mechanics-replay: "<<e.what()<<'\n';return 1;}
}
