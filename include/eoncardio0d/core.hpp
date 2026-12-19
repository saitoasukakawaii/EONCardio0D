#pragma once

#include <eon/cuff.hpp>
#include <cstddef>
#include <optional>
#include <string>
#include <vector>

namespace eon::cardio {

// Units: mmHg, mL, seconds. HR is in beats per minute.
enum class Activation { passive, atrium, ventricle, junction, cosine, pressure, mynard, two_hill, cosine_exp, mixed_cosine };

// One pressure per node. Junctions and prescribed pressures (p=pext) have no storage.
// Mynard chambers use the coupled law in mynard.cpp. At other storage nodes
// p - pext = (ep + ea * activation(t)) * (v - v0) + (s + slope*p) * dv/dt.
struct Node {
    std::string name;
    Activation activation = Activation::passive;
    double ep = 0, ea = 0, vinit = 0, v0 = 0, pext = 0, s = 0, slope = 0;
    double start = 0, rise = 0, fall = 0;  // onset also used by the double Hill activation
    double tau1 = 0, tau2 = 0, m1 = 0, m2 = 0;
    double ks = 0, kappa = 0, mu_av = 0;  // s/mL, dimensionless, CGS
    double beta = 0, pactive = 0; // C(Ptm)=C exp(-beta Ptm), cosine chamber pressure amplitude
    double qsource = 0; // Junction only, signed external supply (mL/s)
    // Mixed exponential-passive/linear-active chamber (RK4 only). ep=A*B, ea=Ees.
    double passive_amplitude = 0, passive_exponent = 0, transition = 0, relaxation = 0;
    std::optional<cuff::Wall> cuff_wall{}; // V0 is volume at zero transmural pressure
};

struct MynardHeart {
    std::string name, la, lv, ra, rv;
    double kpc, vpc0, phi, vextra; // mmHg, mL, mL, mL
};

struct MynardValve {
    double amax, amin, length, kvo, kvc, rho, zeta0; // CGS geometry and pressure rates
};

struct Bed {
    double r0, ptm0, pzf, pext;
};

// A positive flow goes from the upstream node to the downstream node.
// p_from - p_to = r*q + l*dq/dt + k*q*abs(q) on a conducting branch.
struct Branch {
    std::string name, from, to;
    double r = 0, l = 0, k = 0, qinit = 0;
    bool valve = false;
    // CQ > 0 selects an orifice. Kp > 0 adds leaflet dynamics.
    double cq = 0, kp = 0, kf = 0, kb = 0, kv = 0, stop = 0, reference = 0;
    std::optional<MynardValve> dynamic_valve{};
    std::optional<Bed> bed{};
    double min_angle = 0;  // Leaflet lower stop in radians, also the initial angle
    bool cuff_resistor = false; // R specified at initial segment volume
};

// Names AV and Q_AV refer to the same flow channel.
inline std::string flow_column(const Branch& branch) {
    return branch.name.rfind("Q_", 0) == 0 ? branch.name : "Q_" + branch.name;
}

struct Diaphragm {
    std::string name, atrium, ventricle;
    double mass, area, ke, kf, ksta, kstv;
};

// A layer expands to two compliant compartments and three resistances.
// V1/V2 are reference blood volumes at Ptm1/Ptm2, not zero-pressure volumes.
struct CoronaryLayer {
    std::string name, from, to, heart, wall;
    double depth, alpha, c1, c2, v1, v2, ptm1, ptm2, r1, rm, r2;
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
    std::vector<MynardHeart> hearts;
    std::vector<CoronaryLayer> coronary;  // use add_coronary_layer to expand the ports too
    int stable_cycles = 1; // required consecutive phase-matched passes
    std::optional<cuff::Protocol> cuff_protocol{};
};

// Weighted volume change seen by a shared bladder, relative to initialization.
inline double cuff_displacement(const Config& cfg, const std::vector<double>& volumes) {
    double ml = 0;
    for (std::size_t i = 0; i < cfg.nodes.size(); ++i) {
        const auto& n = cfg.nodes[i];
        if (n.cuff_wall) ml += n.cuff_wall->transmission * (volumes.at(i) - n.vinit);
    }
    return ml;
}

// YAML and JSON composites are expanded before they reach the numerical kernel.
void add_coronary_layer(Config& cfg, const CoronaryLayer& layer);
void replace_rcr_with_r(Config& cfg, const std::string& bed, const std::string& reservoir);

struct State {
    std::vector<double> p, v, q;  // node order for p,v and branch order for q
    std::vector<double> motion;   // leaflet pairs, diaphragm pairs, then valve opening fractions
    std::vector<double> ppc;      // algebraic pericardial pressure, in heart order
    std::vector<double> qforward; // RK4 step mean of max(Q,0) at the stages
    std::vector<double> qmean;    // RK4 stage-weighted mean flows over this step
};

namespace detail { struct Stepper; class Boundaries; }

class Network {
public:
    explicit Network(Config config);
    const Config& config() const noexcept { return cfg_; }
    State initial() const;
    // Implicit Euler or explicit RK4 at the new time. On failure the caller retains the old state.
    State step(double t_new, double h, const State& previous) const;

private:
    friend struct detail::Stepper;
    friend class detail::Boundaries;
    struct Link { std::size_t from, to; };
    Config cfg_;
    std::vector<Link> links_, kg_links_;
    std::size_t n_motion_ = 0, zeta_offset_ = 0;
    std::vector<double> hill_norm_;
    std::vector<std::size_t> constrained_;  // RK pressure unknowns, in node order
    std::vector<std::size_t> cardiac_, cardiac_index_; // LA, RA, LV, RV per heart
    struct LayerPorts { std::size_t heart, a, v, inlet, mid, outlet; };
    std::vector<LayerPorts> layers_;
    std::vector<bool> coronary_leg_;
    void prepare_coronary();
    void coronary_flow(State& y) const;
    void check_step(double time, double h, const State& previous) const;
    void elastance(double time, std::vector<double>& result) const;
    void cardiac_pressure(State& y, detail::Stepper& work) const;
    void rk_rates(State& y, State& dy, double h, detail::Stepper& work) const;
    void rk_constraints(State& y, State& dy, double h, detail::Stepper& work) const;
    void rk_stage(double time, double h, State& y, State& dy, detail::Stepper& work) const;
    void rk_step(double time, double h, const State& previous, detail::Stepper& work) const;
    void solve(double time, double h, const State& previous, bool initializing, detail::Stepper& work) const;
};

struct Result {
    std::vector<State> beat;  // right endpoints dt, 2*dt, ..., T
    int cycles = 0;
    bool converged = false;
    std::size_t worst_channel = 0;  // index in p, v, q, motion order
    double boundary_net_ml = 0;  // external net exchange via prescribed pressure and flow
    double dt = 0, beat_error = 0, volume_initial = 0, volume_max_drift = 0;
    int stable_cycles = 0; // current streak, excluding the initial beat
};

Result simulate(const Config& cfg);

} // namespace eon::cardio
