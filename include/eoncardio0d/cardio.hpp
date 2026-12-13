#pragma once

#include <cstddef>
#include <filesystem>
#include <string>
#include <vector>

namespace eon::cardio {

// Units: mmHg, mL, seconds. HR is in beats per minute.
enum class Activation { passive, atrium, ventricle, junction, cosine, pressure };

// One pressure per node. Junctions and prescribed pressures (p=pext) have no storage.
// At other nodes
// p - pext = (ep + ea * activation(t)) * (v - v0) + (s + slope*p) * dv/dt.
struct Node {
    std::string name;
    Activation activation = Activation::passive;
    double ep = 0, ea = 0, vinit = 0, v0 = 0, pext = 0, s = 0, slope = 0;
    double start = 0, rise = 0, fall = 0;  // cosine activation, seconds
};

// A positive flow goes from the upstream node to the downstream node.
// p_from - p_to = r*q + l*dq/dt + k*q*abs(q) on a conducting branch.
struct Branch {
    std::string name, from, to;
    double r = 0, l = 0, k = 0, qinit = 0;
    bool valve = false;
    // CQ > 0 selects an orifice. Kp > 0 adds leaflet dynamics.
    double cq = 0, kp = 0, kf = 0, kb = 0, kv = 0, stop = 0, reference = 0;
};

struct Diaphragm {
    std::string name, atrium, ventricle;
    double mass, area, ke, kf, ksta, kstv;
};

struct Config {
    std::string title;
    double hr = 75;
    int steps_per_cycle = 800, max_cycles = 80;
    double tol = 1e-5;
    std::vector<Node> nodes;
    std::vector<Branch> branches;
    std::vector<Diaphragm> diaphragms;
    bool rk4 = false;
    int min_cycles = 2;
    bool relative_l2 = false;
    bool bounded_leaflet = false;  // constrain geometry also at RK trial stages
};

// YAML and JSON composites are expanded before they reach the numerical kernel.
Config parse_config(const std::string& json);
Config parse_yaml(const std::string& yaml);
Config load_config(const std::filesystem::path& path);
void replace_rcr_with_r(Config& cfg, const std::string& bed, const std::string& reservoir);

struct State {
    std::vector<double> p, v, q;  // node order for p,v and branch order for q
    std::vector<double> motion;   // angle, rate pairs then displacement, rate pairs
    std::vector<double> qforward; // RK4 step mean of max(Q,0) at the stages
    std::vector<double> qmean;    // RK4 stage-weighted mean flows over this step
};

class Network {
public:
    explicit Network(Config config);
    const Config& config() const noexcept { return cfg_; }
    State initial() const;
    // Implicit Euler or explicit RK4 at the new time. On failure the caller retains the old state.
    State step(double t_new, double h, const State& previous) const;

private:
    struct Link { std::size_t from, to; };
    Config cfg_;
    std::vector<Link> links_, kg_links_;
    std::size_t n_motion_ = 0;
    State rk_step(double time, double h, const State& previous) const;
    std::vector<double> elastance(double time) const;
    State solve(double time, double h, const State& previous, bool initializing) const;
};

struct Result {
    std::vector<State> beat;  // right endpoints dt, 2*dt, ..., T
    int cycles = 0;
    bool converged = false;
    std::size_t worst_channel = 0;  // index in p, v, q, motion order
    double boundary_net_ml = 0;  // accumulated inflow minus outflow at prescribed pressures
    double dt = 0, beat_error = 0, volume_initial = 0, volume_max_drift = 0;
};

Result simulate(const Config& cfg);

} // namespace eon::cardio
