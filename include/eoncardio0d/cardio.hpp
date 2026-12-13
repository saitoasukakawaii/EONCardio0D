#pragma once

#include <cstddef>
#include <filesystem>
#include <string>
#include <vector>

namespace eon::cardio {

// Units: mmHg, mL, seconds. HR is in beats per minute.
enum class Activation { passive, atrium, ventricle, junction, cosine };

// One pressure per node. A junction has no storage. Otherwise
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
};

struct Config {
    std::string title;
    double hr = 75;
    int steps_per_cycle = 800, max_cycles = 80;
    double tol = 1e-5;
    std::vector<Node> nodes;
    std::vector<Branch> branches;
};

// JSON composites are expanded before they reach the numerical kernel.
Config parse_config(const std::string& json);
Config load_config(const std::filesystem::path& path);
void replace_rcr_with_r(Config& cfg, const std::string& bed, const std::string& reservoir);

struct State {
    std::vector<double> p, v, q;  // node order for p,v and branch order for q
};

class Network {
public:
    explicit Network(Config config);
    const Config& config() const noexcept { return cfg_; }
    State initial() const;
    // Backward Euler at the new time. On failure the caller retains the old state.
    State step(double t_new, double h, const State& previous) const;

private:
    struct Link { std::size_t from, to; };
    Config cfg_;
    std::vector<Link> links_;
    std::vector<double> elastance(double time) const;
    State solve(double time, double h, const State& previous, bool initializing) const;
};

struct Result {
    std::vector<State> beat;  // right endpoints dt, 2*dt, ..., T
    int cycles = 0;
    bool converged = false;
    double dt = 0, beat_error = 0, volume_initial = 0, volume_max_drift = 0;
};

Result simulate(const Config& cfg);

} // namespace eon::cardio
