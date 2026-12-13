// Tonini et al. DOI 10.1002/nme.7648, Table 1, Eqs. 6-7, 18.
// Solve each nonlinear valve at the same implicit time as the EON network.
#include <eoncardio0d/cardio.hpp>
#include <yaml-cpp/yaml.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <set>
#include <stdexcept>
using namespace eon::cardio;

double resistance(double jump) {
    constexpr double lo=.0063, hi=94168., pi=3.14159265358979323846;
    return std::sqrt(lo*hi)*std::pow(hi/lo,std::atan(-100*pi*jump)/pi);
}

int main(int argc,char** argv) {
    const bool states=argc==6 && std::string(argv[5])=="--states";
    if (!states && argc!=5) throw std::invalid_argument("input.yaml nsteps SV_initial output.csv [--states]");
    auto model=YAML::LoadFile(argv[1]);
    std::set<std::string> valves;
    for (auto m: model["modules"]) {
        if (m["type"].as<std::string>()=="ToniniValve") {
            valves.insert(m["name"].as<std::string>());
            m["type"]="R";
            m["R"]=94168.;
        }
    }
    auto cfg=parse_yaml(YAML::Dump(model));
    const int n=std::stoi(argv[2]);
    cfg.steps_per_cycle=n;
    if (n<=0 || cfg.hr!=80 || cfg.max_cycles!=25 || valves.size()!=4 || cfg.rk4)
        throw std::invalid_argument("expected the 25-cycle healthy EON implicit case");
    const double dt=60./cfg.hr/n;
    std::map<std::string,std::size_t> node;
    for (std::size_t j=0; j<cfg.nodes.size(); ++j) node[cfg.nodes[j].name]=j;
    cfg.nodes.at(node.at("SV")).vinit=std::stod(argv[3]);
    struct Gate { std::size_t idx, a, b; };
    std::vector<Gate> gates;
    for (std::size_t k=0; k<cfg.branches.size(); ++k) {
        const auto& e=cfg.branches[k];
        if (valves.count(e.name)) gates.push_back({k,node.at(e.from),node.at(e.to)});
    }
    if (gates.size()!=4) throw std::runtime_error("missing valve");
    auto y=Network(cfg).initial();
    std::ofstream file(argv[4]);
    file<<std::setprecision(16)<<"beat,phase";
    for (const auto& c: cfg.nodes) {
        if (!states) file<<",V_"<<c.name<<",P_"<<c.name;
        else file<<(c.name=="LA" || c.name=="LV" || c.name=="RA" || c.name=="RV" ? ",V_" : ",P_")<<c.name;
    }
    const auto inertial=[](const std::string& b){return b=="art" || b=="ven" || b=="part" || b=="pven";};
    for (const auto& b: cfg.branches) if (!states || inertial(b.name)) file<<",Q_"<<b.name;
    file<<'\n';
    auto emit=[&](int beat,double phase) {
        file<<beat<<','<<phase;
        for (std::size_t k=0; k<y.p.size(); ++k) {
            const auto& c=cfg.nodes[k].name;
            if (!states) file<<','<<y.v[k]<<','<<y.p[k];
            else file<<','<<(c=="LA" || c=="LV" || c=="RA" || c=="RV" ? y.v[k] : y.p[k]);
        }
        for (std::size_t k=0; k<y.q.size(); ++k)
            if (!states || inertial(cfg.branches[k].name)) file<<','<<y.q[k];
        file<<'\n';
    };
    if (states) emit(0,0.);
    auto volume=[](const State& s){return std::accumulate(s.v.begin(),s.v.end(),0.);};
    const double initial=volume(y);
    double drift=0, flux=0;
    int iterations=0;
    for (int beat=1; beat<=25; ++beat) {
        for (int j=1; j<=n; ++j) {
            for (int pass=1;;++pass) {
                if (pass>30) throw std::runtime_error("nonlinear valve failed to converge");
                auto trial=Network(cfg).step(j*dt,dt,y);
                double residual=0;
                for (const auto& g: gates) {
                    const double jump=trial.p[g.a]-trial.p[g.b];
                    const double r=resistance(jump);
                    cfg.branches[g.idx].r=r;
                    residual=std::max(residual,std::abs(trial.q[g.idx]-jump/r));
                }
                if (residual < 1e-7) {
                    flux=std::max(flux,residual);
                    iterations=std::max(iterations,pass);
                    y=std::move(trial);
                    break;
                }
            }
            drift=std::max(drift,std::abs(volume(y)-initial));
            if (states || beat>=24) emit(beat,j*dt);
        }
    }
    file.close();
    std::cout<<std::setprecision(13)<<"EON "<<argv[4]<<" n "<<n<<" total_ml "<<initial
             <<" drift_ml "<<drift<<" valve_error_ml_s "<<flux<<" passes "<<iterations<<'\n';
    if (!file || !(drift<1e-7)) throw std::runtime_error("output or blood volume budget");
}
