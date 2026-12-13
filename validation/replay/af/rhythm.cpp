// Scarsoglio et al., 2014, arXiv:1409.2814, sections 2.1-2.2.
// The network and integrator are the production EONCardio0D C++ library.
// Each RR boundary changes the timing, never the stored blood or valve states.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <stdexcept>

using namespace eon::cardio;
namespace {
using Row = std::map<std::string,double>;
struct Moments {
    double integral = 0, second = 0;
    void add(double x, double h) {
        integral += h*x;
        second += h*x*x;
    }
};

double total(const State& y) {
    return std::accumulate(y.v.begin(), y.v.end(), 0.);
}

void simulate(Config c, const std::string& mode, double dt, std::istream& input, std::ostream& csv) {
    if ((mode!="nsr" && mode!="af" && mode!="control") || !(dt>=1.e-6 && dt<=.00025))
        throw std::invalid_argument("mode or step out of bounds");
    std::map<std::string,size_t> nodes, angles;
    for (size_t i=0; i<c.nodes.size(); ++i) nodes[c.nodes[i].name]=i;
    size_t k=0;
    for (const auto& b:c.branches) if (b.kp>0) { angles[b.name]=k; k+=2; }
    const auto lv=nodes.at("LV"), rv=nodes.at("RV"), la=nodes.at("LA"), ra=nodes.at("RA");
    const auto ao=nodes.at("AO"), pa=nodes.at("PA"), sv=nodes.at("SV"), pv=nodes.at("PV");
    const std::array<size_t,4> valve{angles.at("MV"),angles.at("AV"),angles.at("TV"),angles.at("PValve")};
    const std::array<std::string,12> names{"Pla","Plv","Pra","Prv","Vla","Vlv","Vra","Vrv","Psas","Ppas","Psvn","Ppvn"};
    std::map<std::string,size_t> edge;
    for (size_t i=0; i<c.branches.size(); ++i) edge[c.branches[i].name] = i;
    const auto av = edge.at("AV"), mv = edge.at("MV");
    State y;
    double rr, last=.8, before=.8, initial=0, drift=0;
    size_t beat=0;
    csv << std::setprecision(16);
    while (input>>rr) {
        if (!(rr>.2025 && rr<10)) throw std::runtime_error("RR too short for ventricular contraction or invalid");
        const int n=static_cast<int>(std::ceil(rr/dt));
        const double h=rr/n;
        const double emax=mode=="af" ? .59*last/before + .91 : 2.5;
        c.hr=60/rr;
        c.steps_per_cycle=n;
        for (auto i:{la,ra}) {
            auto& a=c.nodes.at(i);
            a.start=.875*rr;
            a.rise=a.fall=.0625*rr;
            if (mode!="nsr") a.ea=0;
        }
        for (auto i:{lv,rv}) {
            auto& v=c.nodes.at(i);
            v.rise=.3*std::sqrt(rr);
            v.fall=.5*v.rise;
        }
        c.nodes[lv].ea=emax-c.nodes[lv].ep;
        Network net(c);
        if (!beat) {
            y=net.initial();
            initial=total(y);
            if (std::abs(initial-5249.94)>1.e-6) throw std::runtime_error("check Table 3 blood volume");
        }
        const State start=y;
        std::array<State,4> closure;
        std::array<bool,4> found{};
        std::array<Moments,12> moments{};
        double net_av=0, net_mv=0, ed_s=0, es_s=0;
        double work=0, amin=y.p[ao], amax=amin, pmin=y.p[pa], pmax=pmin;
        for (int j=1; j<=n; ++j) {
            auto z=net.step(j*h,h,y);
            net_av+=z.qmean.at(av)*h;
            net_mv+=z.qmean.at(mv)*h;
            for (size_t v=0; v<4; ++v) {
                auto a=valve[v];
                if (!found[v] && y.motion[a]>0 && z.motion[a]<=0) {
                    if (v==0) ed_s=j*h;
                    if (v==1) es_s=j*h;
                    closure[v]=z;
                    found[v]=true;
                }
            }
            // Work delivered by the LV, in mmHg mL, then close the PV polygon.
            work-=.5*(y.p[lv]+z.p[lv])*(z.v[lv]-y.v[lv]);
            const std::array<double,12> x{z.p[la],z.p[lv],z.p[ra],z.p[rv],
                z.v[la],z.v[lv],z.v[ra],z.v[rv],z.p[ao],z.p[pa],z.p[sv],z.p[pv]};
            for (size_t i=0;i<x.size();++i) moments[i].add(x[i],h);
            amin=std::min(amin,z.p[ao]); amax=std::max(amax,z.p[ao]);
            pmin=std::min(pmin,z.p[pa]); pmax=std::max(pmax,z.p[pa]);
            drift=std::max(drift,std::abs(total(z)-initial));
            y=std::move(z);
        }
        work-=.5*(start.p[lv]+y.p[lv])*(start.v[lv]-y.v[lv]);
        Row r{{"RR",rr},{"beat",double(beat+1)},{"Emax",emax},{"SW",work*.000133322},
              {"Psas_s",amax},{"Psas_d",amin},{"Pp",amax-amin},{"Ppas_s",pmax},{"Ppas_d",pmin},
              {"AV_net",net_av},{"MV_net",net_mv},{"ed_s",ed_s},{"es_s",es_s},
              {"delta_lv",y.v[lv]-start.v[lv]},{"drift",drift},{"unresolved",0}};
        for (size_t i=0;i<4;++i) {
            // No distinct event for a beat that begins with a shut inlet
            // or cannot eject. Record it explicitly, never drop that beat.
            if (!found[i]) { closure[i]=i%2 ? closure[i-1] : start; r["unresolved"]+=1; }
            const auto& z=closure[i];
            const std::string side=i<2?"l":"r", tag=i%2?"es":"ed";
            const auto a=i<2?la:ra, v=i<2?lv:rv;
            r["P"+side+"a"+tag]=z.p[a]; r["P"+side+"v"+tag]=z.p[v];
            r["V"+side+"a"+tag]=z.v[a]; r["V"+side+"v"+tag]=z.v[v];
        }
        r["SV"]=r.at("Vlved")-r.at("Vlves");
        r["EF"]=100*r["SV"]/r.at("Vlved");
        r["CO"]=.06*r["SV"]/rr;
        for (size_t i=0;i<names.size();++i) {
            r[names[i]]=moments[i].integral/rr;
            r[names[i]+"_m2"]=moments[i].second/rr;
        }
        if (beat==0) {
            for (const auto& e:r) csv << e.first << ',';
            csv << "dt_s\n";
        }
        for (const auto& e:r) csv << e.second << ',';
        csv << h << '\n';
        before=last; last=rr; ++beat;
    }
    if (!input.eof() || !csv || beat==0 || drift>=1.e-6) throw std::runtime_error("bad input, output or mass balance");
    std::cout << mode << " beats " << beat << " initial_mL " << initial << " max_drift_mL " << drift << '\n';
}
}
int main(int argc, char** argv) try {
    if (argc!=6) throw std::invalid_argument("rhythm NETWORK.yaml MODE DT RR.txt OUT.csv");
    std::ifstream f(argv[4]);
    std::ofstream out(argv[5]);
    if (!f || !out) throw std::runtime_error("cannot open rhythm files");
    simulate(load_config(argv[1]),argv[2],std::stod(argv[3]),f,out);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
