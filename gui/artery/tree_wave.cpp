// Separate, standalone 1D experiment. The coupled manifest is never rewritten.
#include <eoncardio1d/CoupledNetwork.hpp>
#include <yaml-cpp/yaml.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

int eon_mixed_main(int, char**);
namespace {
using namespace eon::cardio1d;
void require(bool ok,const char* msg) {
    if (!ok) throw std::invalid_argument(msg);
}
struct Wave {
    Control kind;
    std::vector<double> t,v;
    std::size_t right=1;
    double sample(double at) const {
        const double alpha=(at-t[right-1])/(t[right]-t[right-1]);
        return std::lerp(v[right-1],v[right],alpha);
    }
};
void solve(const YAML::Node& doc) {
    const double duration=doc["duration"].as<double>();
    const int steps=doc["steps"].as<int>();
    require(duration>0 && duration<=60 && steps>0 && steps<=10000,"Invalid time grid");
    const auto config=doc["config"];
    require(config["solver"]["couplingConservativeJunctions"].as<bool>(),"Require conservative junctions");
    CoupledNetwork net(config);
    const auto& ports=net.ports();
    require(!ports.empty() && ports.size()<=64 && ports.size()*steps<=100000,"Port sample limit");
    std::map<std::size_t,Wave> waves;
    for (const auto& row:doc["waves"]) {
        const auto node=row["node"].as<std::size_t>();
        const auto kind=row["kind"].as<std::string>();
        require(kind=="pressure" || kind=="flow","Invalid port quantity");
        Wave w{};
        w.kind=kind=="flow"?Control::outflow:Control::pressure;
        for (const auto& p:row["samples"]) {
            require(p.IsSequence() && p.size()==2,"Invalid sample");
            const double t=p[0].as<double>(),v=p[1].as<double>();
            require(std::isfinite(t) && std::isfinite(v) && (w.t.empty()?t==0:t>w.t.back()),"Invalid waveform");
            w.t.push_back(t);w.v.push_back(v);
        }
        require(w.t.size()>=2 && w.t.back()>=duration,"Incomplete waveform");
        require(waves.emplace(node,std::move(w)).second,"Duplicate port");
    }
    require(waves.size()==ports.size(),"Wrong number of waveforms");
    for (const auto& p:ports) require(waves.count(p.node),"Missing external port");
    std::ofstream out("ports.csv");
    out.exceptions(std::ios::badbit|std::ios::failbit);
    out << std::setprecision(17) << "start_s,end_s,volume_residual_m3";
    for (const auto& p:ports) out << ",n" << p.node << "_Pa,n" << p.node << "_m3_s";
    out << '\n';
    std::vector<PortCommand> commands;
    int iterations=0;
    for (int i=1;i<=steps;++i) {
        const double start=net.time(), end=duration*(double(i)/steps);
        double residual=0;
        std::vector<double> pressure(ports.size()),volume(ports.size());
        while (net.time()<end) {
            const double now=net.time();
            double dt=std::min(end-now,.75*net.maxDt());
            for (auto& [id,w]:waves) {
                while (w.right+1<w.t.size() && w.t[w.right]<=now) ++w.right;
                dt=std::min(dt,w.t[w.right]-now);
            }
            require(dt>0 && now+dt>now && ++iterations<=500000,"Time step budget exceeded");
            commands.clear();
            for (const auto& p:ports) {
                const auto& w=waves.at(p.node);
                const double sign=w.kind==Control::outflow?axialSign(p.end):1.;
                commands.push_back({p.node,w.kind,sign*w.sample(now+.5*dt)});
            }
            auto r=net.trialStep(dt,commands);
            for (std::size_t j=0;j<ports.size();++j) {
                const auto& a=r.ports.at(j);
                require(a.node==ports[j].node,"Port order changed");
                pressure[j]+=a.meanPressure*dt;
                volume[j]+=axialSign(ports[j].end)*a.outwardVolume;
            }
            residual+=r.volumeResidual;
            net.commit();
        }
        out << start << ',' << net.time() << ',' << residual;
        for (std::size_t j=0;j<ports.size();++j)
            out << ',' << pressure[j]/(net.time()-start) << ',' << volume[j]/(net.time()-start);
        out << '\n';
    }
    out.close();
}
}
int main(int argc,char** argv) {
    if (argc!=2 || std::string(argv[1])!="--tree-wave") return eon_mixed_main(argc,argv);
    try {
        solve(YAML::LoadFile("waves.json"));
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 2;
    }
}
