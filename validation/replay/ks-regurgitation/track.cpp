// Closed-loop KS RK4 cases. Track phase-matched errors beyond the first pass.
#include <eoncardio0d/cardio.hpp>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

using namespace eon::cardio;
namespace fs = std::filesystem;
using Names = std::vector<std::string>;
using Beat = std::vector<State>;

static const auto channels = {&State::p, &State::v, &State::q, &State::motion};

static Names labels(const Config& c) {
    Names names;
    for (const auto& n : c.nodes) names.push_back("P_"+n.name);
    for (const auto& n : c.nodes) names.push_back("V_"+n.name);
    for (const auto& b : c.branches) names.push_back("Q_"+b.name);
    for (const auto& b : c.branches) if (b.kp>0) {
        names.push_back("Theta_rad_"+b.name);
        names.push_back("Omega_rad_s_"+b.name);
    }
    return names;
}

static void write(const fs::path& path, const Config& c, const Beat& beat, double dt) {
    std::ofstream out(path);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out << std::setprecision(17) << "phase_s";
    for (const auto& label : labels(c)) out << ',' << label;
    for (const auto& b : c.branches) out << ",Mean_Q_" << b.name;
    out << '\n';
    for (size_t i=0; i<beat.size(); ++i) {
        const State& y = beat[i];
        out << (i+1)*dt;
        for (auto m : channels) for (double x : y.*m) out << ',' << x;
        for (double x : y.qmean) out << ',' << x;
        out << '\n';
    }
    out.close();
}

static double total(const State& y) {
    return std::accumulate(y.v.begin(), y.v.end(), 0.);
}

int main(int argc, char** argv) try {
    if (argc!=5) throw std::invalid_argument("track CASE.yaml STEPS MAX_BEATS DIRECTORY");
    Config cfg = load_config(argv[1]);
    cfg.steps_per_cycle = std::stoi(argv[2]);
    cfg.max_cycles = std::stoi(argv[3]);
    const fs::path dir(argv[4]);
    fs::create_directories(dir);
    if (!cfg.rk4 || cfg.relative_l2 || cfg.steps_per_cycle<2 || cfg.max_cycles<11 ||
        cfg.hr!=60 || cfg.tol!=.001 || !cfg.hearts.empty() || !cfg.diaphragms.empty() ||
        cfg.nodes.size()!=10 || cfg.branches.size()!=10)
        throw std::invalid_argument("Expected KS RK4 with 1 s period and 0.001 peak tolerance");
    const Network net(cfg);
    State y = net.initial();
    const auto names = labels(cfg);
    const double v0 = total(y), dt = 1./cfg.steps_per_cycle;
    Beat prev(cfg.steps_per_cycle);
    auto node = [&](const std::string& name) {
        for (size_t i=0; i<cfg.nodes.size(); ++i) if (cfg.nodes[i].name==name) return i;
        throw std::runtime_error("Missing node "+name);
    };
    int streak=0;
    bool first=false;
    double drift=0;
    std::ofstream log(dir/"history.csv");
    log.exceptions(std::ios::badbit | std::ios::failbit);
    log << std::setprecision(17)
        << "beat,beat_error,worst,pass_streak,drift_ml,flow_spread_ml,AV_net_ml,PV_net_ml,node_balance_ml";
    for (const auto& n : cfg.nodes) log << ",dV_" << n.name;
    log << '\n';
    for (int beat=1; beat<=cfg.max_cycles; ++beat) {
        const State start=y;
        std::vector<double> diff(names.size()), scale(names.size(),1), flux(cfg.branches.size());
        for (size_t i=0; i<prev.size(); ++i) {
            y=net.step((i+1)*dt,dt,y);
            drift=std::max(drift, std::abs(total(y)-v0));
            if (drift>=1e-7) throw std::runtime_error("Total volume drift");
            size_t k=0;
            for (auto m : channels) {
                const auto& v=y.*m;
                for (size_t j=0; j<v.size(); ++j,++k) {
                    if (!std::isfinite(v[j])) throw std::runtime_error("Nonfinite state");
                    if (beat>1) {
                        diff.at(k)=std::max(diff.at(k), std::abs(v[j]-(prev[i].*m)[j]));
                        scale.at(k)=std::max(scale.at(k), std::abs(v[j]));
                    }
                }
            }
            if (k!=names.size()) throw std::runtime_error("Unexpected channels");
            for (size_t j=0; j<flux.size(); ++j) flux[j]+=dt*y.qmean.at(j);
            prev[i]=y;
        }
        if (beat==1) continue;
        for (size_t j=0; j<diff.size(); ++j) diff[j]/=scale[j];
        const auto worst=std::max_element(diff.begin(),diff.end());
        const auto range=std::minmax_element(flux.begin(),flux.end());
        auto net_flow = [&](const std::string& name) {
            for (size_t j=0; j<flux.size(); ++j) if (cfg.branches[j].name==name) return flux[j];
            throw std::runtime_error("Missing valve "+name);
        };
        std::vector<double> delta(cfg.nodes.size());
        for (size_t j=0; j<flux.size(); ++j) {
            if (!std::isfinite(flux[j])) throw std::runtime_error("Invalid step flux");
            const auto& b=cfg.branches[j];
            delta[node(b.from)]-=flux[j];
            delta[node(b.to)]+=flux[j];
        }
        double residual=0;
        for (size_t j=0; j<delta.size(); ++j)
            residual=std::max(residual, std::abs(y.v[j]-start.v[j]-delta[j]));
        if (residual>=1e-7) throw std::runtime_error("Node balance");
        streak=(beat>=11 && *worst<cfg.tol) ? streak+1 : 0;
        log << beat << ',' << *worst << ',' << names[worst-diff.begin()] << ',' << streak
            << ',' << drift << ',' << *range.second-*range.first
            << ',' << net_flow("AV") << ',' << net_flow("PValve") << ',' << residual;
        for (size_t j=0; j<y.v.size(); ++j) log << ',' << y.v[j]-start.v[j];
        log << '\n';
        if (beat==11) write(dir/"snapshot.csv",cfg,prev,dt);
        if (!first && streak) {
            write(dir/"first.csv",cfg,prev,dt);
            first=true;
        }
        if (beat==cfg.max_cycles) {
            write(dir/"last.csv",cfg,prev,dt);
            break;
        }
    }
    log.close();
    return streak>=5 ? 0 : 2;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
