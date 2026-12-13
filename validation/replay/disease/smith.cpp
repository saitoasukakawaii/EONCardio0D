// Smith et al. (2004), Physiome exposure 9d046663ba5cac5c8a61ac146183614b.
// EONCardio0D owns the six-volume balance and the inertial one-way branches.
// This adapter closes the non-linear septal and pericardial pressure law.
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

using namespace eon::cardio;
namespace {
constexpr double k = 7.500616827;      // PMR pressure unit (labelled kPa) to mmHg
constexpr double T = .75;
struct WallState { double left, right, septal; };

WallState walls(double t, const State& y) {
    const double phase = std::fmod(t,T) - .375;
    const double e = std::exp(-80*phase*phase);
    const double lv = y.v[0], rv = y.v[1];
    const double surround = -4 + .5003*std::expm1(.03*(lv+rv-200));
    auto left = [=](double d) {
        return e*2.8798*(lv-d) + (1-e)*.1203*std::expm1(.033*(lv-d));
    };
    auto right = [=](double d) {
        return e*.585*(rv+d) + (1-e)*.2157*std::expm1(.023*(rv+d));
    };
    auto force = [&](double d) {
        const double sept = e*48.754*(d-2)+(1-e)*1.1101*std::expm1(.435*(d-2));
        return sept - left(d) + right(d);
    };
    double a = -60, b = 60;
    if (!(force(a)<0 && force(b)>0)) throw std::runtime_error("septal bracket");
    for (int j=0; j<50; ++j) {
        const double x = (a+b)*.5;
        if (force(x)>0) b=x; else a=x;
    }
    const double d = (a+b)*.5;
    return {left(d)+surround, right(d)+surround, d};
}

Config circuit() {
    Config cfg;
    cfg.hr = 80;
    auto storage = [&](std::string id, double vol, double elastance, double external) {
        Node a;
        a.name=id; a.ep=k*elastance; a.vinit=vol; a.pext=k*external;
        cfg.nodes.push_back(a);
    };
    storage("LV",94.6812,1,0); storage("RV",90.7302,1,0);
    storage("PA",43.0123,.369,-4); storage("PU",808.4579,.0073,-4);
    storage("AO",133.3381,.6913,0); storage("VC",329.7803,.0059,0);
    auto link = [&](std::string name, std::string from, std::string to,
                    double r, double l=0, double q=0) {
        Branch b;
        b.name=name; b.from=from; b.to=to; b.r=k*r; b.l=k*l;
        b.valve=(l>0); b.qinit=q;
        cfg.branches.push_back(b);
    };
    link("MV","PU","LV",.0158,.000076968,245.5813);
    link("AV","LV","AO",.018,.00012189);
    link("TV","VC","RV",.0237,.000080093,190.0661);
    link("PV","RV","PA",.0055,.00014868);
    link("pul","PA","PU",.1552);
    link("sys","AO","VC",1.0889);
    return cfg;
}

State advance(Config& cfg, double t, double dt, const State& old) {
    State trial=old;
    // A pressure-offset iteration. The artificial unit elastance cancels at
    // convergence. The original state is held fixed through the outer loop.
    for (int iter=0;iter<12;++iter) {
        const auto p=walls(t,trial);
        cfg.nodes[0].pext=k*(p.left-trial.v[0]);
        cfg.nodes[1].pext=k*(p.right-trial.v[1]);
        State y=Network(cfg).step(t,dt,old);
        const double change=std::max(std::abs(y.v[0]-trial.v[0]),std::abs(y.v[1]-trial.v[1]));
        if (change<1e-9) {
            const auto check=walls(t,y);
            if (std::max(std::abs(check.left-y.p[0]/k),std::abs(check.right-y.p[1]/k))<1e-8)
                return y;
        }
        trial=std::move(y);
    }
    throw std::runtime_error("Ventricular coupling did not converge");
}
} // namespace

int main(int argc,char** argv) {
    if (argc!=2) return 1;
    std::ofstream f(argv[1]);
    f.exceptions(std::ios::badbit|std::ios::failbit);
    f<<std::setprecision(17)<<"t,V_LV,V_RV,V_PA,V_PU,V_AO,V_VC,Q_MV,Q_AV,Q_TV,Q_PV,Q_pul,Q_sys,P_LV,P_RV,P_PA,P_PU,P_AO,P_VC,V_spt\n";
    Config cfg=circuit();
    State y=Network(cfg).initial();
    auto volume=[](const State& s){return std::accumulate(s.v.begin(),s.v.end(),0.0);};
    const double v0=volume(y);
    double drift=0.;
    constexpr int steps=30000;
    for (int i=1;i<=4*steps;++i) {
        const double t=T*i/steps;
        y=advance(cfg,t,T/steps,y);
        drift=std::max(drift,std::abs(volume(y)-v0));
        if (i%10==0) {
            f<<t;
            for (auto x:y.v) f<<','<<x;
            for (auto x:y.q) f<<','<<x;
            for (auto x:y.p) f<<','<<x/k;
            f<<','<<walls(t,y).septal<<'\n';
        }
    }
    std::cout<<std::setprecision(14)<<"EON initial volume and drift "<<v0<<' '<<drift<<'\n';
    return drift<1e-7?0:2;
}
