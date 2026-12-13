// Continuous KS 2006a trajectories. Keep one beat in memory and report every beat,
// including those after the first tolerance crossing. Same t_new as simulate().
#include <eoncardio0d/cardio.hpp>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

using namespace eon::cardio;
using Vec = std::vector<double>;

double total(const State& s) {
    return std::accumulate(s.v.begin(),s.v.end(),0.);
}

int main(int argc, char** argv) {
    if (argc!=3) throw std::runtime_error("cycles config.yaml steps_per_second");
    Config cfg=load_config(argv[1]);
    const int n=std::stoi(argv[2]);
    cfg.steps_per_cycle=n;
    if (!cfg.rk4 || cfg.relative_l2 || cfg.hr!=60 || cfg.tol!=.001 ||
        (n!=10000 && n!=20000) || cfg.nodes.size()!=10 || cfg.branches.size()!=10 ||
        cfg.diaphragms.size()!=2 || cfg.diaphragms[0].name!="Left")
        throw std::runtime_error("Unexpected KS network");
    const Network net(cfg);
    State s=net.initial();
    if (s.motion.size()!=12) throw std::runtime_error("Expected 4 leaflets and two diaphragms");
    const auto nodes=[&](const std::string& name) {
        for (int i=0;i<10;++i) if (cfg.nodes[i].name==name) return i;
        throw std::runtime_error("Missing node "+name);
    };
    const int lv=nodes("LV"), rv=nodes("RV");
    std::vector<std::string> names;
    for (std::string prefix : {"P_","V_"})
        for (auto& node : cfg.nodes) names.push_back(prefix+node.name);
    std::vector<int> from,to;
    for (auto& b : cfg.branches) {
        from.push_back(nodes(b.from));
        to.push_back(nodes(b.to));
        names.push_back("Q_"+b.name);
    }
    int k=0;
    for (std::string name : {"AV","MV","PValve","TV"}) {
        if (cfg.branches[k++].name!=name) throw std::runtime_error("Unexpected valve order");
        names.push_back("Theta_"+name);
        names.push_back("Omega_"+name);
    }
    for (auto& d : cfg.diaphragms) {
        names.push_back("KG_"+d.name);
        names.push_back("speed_"+d.name);
    }
    const double init=total(s), h=1./n;
    std::vector<State> previous(n);
    std::cout<<"beat,error,worst,pass,P_LV_max,P_RV_max,Q_AV_max,Q_MV_max,Q_PValve_max,Q_TV_max,"
               "KG_left_min_mm,AV_net_ml,PValve_net_ml,spread_ml,drift_ml,node_balance_ml\n"
             <<std::setprecision(16);
    for (int beat=1;beat<=120;++beat) {
        const State start=s;
        Vec diff(names.size()), scale(names.size(),1.), flow(10);
        double lmax=0, rmax=0, xmin=1, drift=0;
        Vec peak(4);
        for (int i=0;i<n;++i) {
            s=net.step((i+1)*h,h,s);
            std::size_t j=0;
            for (auto member : {&State::p,&State::v,&State::q,&State::motion}) {
                const auto& y=s.*member;
                for (std::size_t m=0;m<y.size();++m,++j) {
                    if (!std::isfinite(y[m])) throw std::runtime_error("Nonfinite state");
                    if (beat==1) continue;
                    diff[j]=std::max(diff[j],std::abs(y[m]-(previous[i].*member)[m]));
                    scale[j]=std::max(scale[j],std::abs(y[m]));
                }
            }
            if (j!=names.size() || s.qmean.size()!=10) throw std::runtime_error("Unexpected state");
            previous[i]=s;
            lmax=std::max(lmax,s.p[lv]);
            rmax=std::max(rmax,s.p[rv]);
            xmin=std::min(xmin,s.motion[8]);
            drift=std::max(drift,std::abs(total(s)-init));
            for (int m=0;m<10;++m) {
                if (!std::isfinite(s.qmean[m])) throw std::runtime_error("Nonfinite RK flux");
                flow[m]+=h*s.qmean[m];
                if (m<4) peak[m]=std::max(peak[m],s.q[m]);
            }
        }
        // Each node's inventory increment must equal the signed branch integrals
        // plus the signed sweep, even before the trajectory becomes periodic.
        Vec dv(10);
        for (int m=0;m<10;++m) {
            dv[from[m]]-=flow[m];
            dv[to[m]]+=flow[m];
        }
        for (int m=0;m<2;++m) {
            const auto& d=cfg.diaphragms[m];
            const double sweep=d.area*1e6*(s.motion[8+2*m]-start.motion[8+2*m]);
            dv[nodes(d.atrium)]-=sweep;
            dv[nodes(d.ventricle)]+=sweep;
        }
        double balance=0;
        for (int m=0;m<10;++m)
            balance=std::max(balance,std::abs(s.v[m]-start.v[m]-dv[m]));
        auto limits=std::minmax_element(flow.begin(),flow.end());
        std::size_t worst=0;
        for (std::size_t i=1;i<diff.size();++i)
            if (diff[i]/scale[i] > diff[worst]/scale[worst]) worst=i;
        const double error=diff[worst]/scale[worst];
        std::cout<<beat<<',';
        if (beat==1) std::cout<<",,0";
        else std::cout<<error<<','<<names[worst]<<','<<(error<cfg.tol);
        std::cout<<','<<lmax<<','<<rmax;
        for (double v : peak) std::cout<<','<<v;
        std::cout<<','<<1000*xmin<<','<<flow[0]<<','<<flow[2]<<','<<*limits.second-*limits.first
                 <<','<<drift<<','<<balance<<'\n';
    }
    if (!std::cout) throw std::runtime_error("CSV write failed");
}
