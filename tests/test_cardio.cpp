#include <eoncardio0d/cardio.hpp>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using namespace eon::cardio;
using std::filesystem::path;

void check(bool ok, const std::string& message) {
    if (!ok) throw std::runtime_error(message);
}

void near(double got, double expected, double tolerance = 1e-8) {
    if (!(std::abs(got - expected) <= tolerance)) {
        std::ostringstream message;
        message.precision(17);
        message << "expected " << expected << ", got " << got << " (tol " << tolerance << ')';
        throw std::runtime_error(message.str());
    }
}

template<class F>
void rejects(F action, const std::string& reason) {
    try {
        action();
    } catch (const std::exception&) {
        return;
    }
    throw std::runtime_error("accepted " + reason);
}

double total(const State& y) {
    return std::accumulate(y.v.begin(), y.v.end(), 0.0);
}

template<class T>
std::size_t index_of(const std::vector<T>& elements, const std::string& name) {
    for (std::size_t i = 0; i < elements.size(); ++i) {
        if (elements[i].name == name) return i;
    }
    throw std::runtime_error("missing element " + name);
}

Network network(const std::string& modules) {
    return Network(parse_config(R"({"hr":75,"modules":[)" + modules + "]}"));
}

void decay() {
    auto net = network(R"(
        {"type":"C","name":"A","Vinit":25,"C":2,"V0":5,"Pext":1},
        {"type":"C","name":"B","Vinit":12,"C":3},
        {"type":"R","name":"ab","from":"A","to":"B","R":0.5})");
    auto y = net.initial();
    const double h = 0.05, tau = 0.5 / (1.0/2 + 1.0/3);
    for (int i = 1; i <= 40; ++i) {
        y = net.step(i*h, h, y);
        near(y.p.at(0) - y.p.at(1), 7 * std::pow(1 + h/tau, -i));
        near(total(y), 37);
    }
}

void inlet_storage() {
    for (const std::string kind : {"RC", "RCL", "RLC"}) {
        const double h = 0.1, L = kind == "RC" ? 0.0 : 0.2;
        auto net = network(R"({"type":")" + kind + R"(","name":"ab","from":"A","to":"B",)"
            + (L ? R"("L":0.2,)" : "") + R"("C":2,"Vinit":20,"R":0.3},
            {"type":"C","name":"B","Vinit":3,"C":1})");
        const auto y = net.step(h, h, net.initial());
        const double flow = 7 / (0.3 + L/h + h*1.5);
        near(y.q.at(0), flow);
        near(y.v.at(index_of(net.config().nodes, "A")), 20 - h*flow);
    }
}

void rcr() {
    auto net = network(R"(
        {"type":"C","name":"A","C":1,"Vinit":16},
        {"type":"C","name":"B","C":1,"Vinit":4},
        {"type":"RCR","name":"M","from":"A","to":"B","Rp":0.2,"Rd":0.6,"C":2,"Vinit":12})");
    const double h = 0.1;
    const auto y = net.step(h,h,net.initial());
    const auto& cfg = net.config();
    const auto mid = index_of(cfg.nodes, "M");
    const auto qi = y.q.at(index_of(cfg.branches, "M.in"));
    const auto qo = y.q.at(index_of(cfg.branches, "M.out"));
    near(y.p.at(index_of(cfg.nodes, "A")) - y.p.at(mid), 0.2*qi);
    near(y.p.at(mid) - y.p.at(index_of(cfg.nodes, "B")), 0.6*qo);
    near(y.v.at(mid) - 12, h*(qi - qo));
    near(y.v.at(mid), 2*y.p.at(mid));
    near(total(y), 32);
}

void inertial_valve() {
    auto net = network(R"(
        {"type":"C","name":"A","C":1,"Vinit":10},
        {"type":"C","name":"B","C":1,"Vinit":12},
        {"type":"Valve","name":"ab","from":"A","to":"B","R":0.25,"L":1,"Qinit":2})");
    const double h = 0.1;
    auto y = net.step(h,h,net.initial());
    // A negative pressure drop alone must not stop a positive inertial flow.
    near(y.q.at(0), (2/h - 2)/(1/h + 0.25 + 2*h));
    for (int i = 2; i <= 20; ++i) {
        y = net.step(i*h,h,y);
        check(y.q.at(0) >= 0, "valve backflow");
    }
    near(y.q.at(0), 0);
}

void sealed_chamber() {
    auto net = network(R"({"type":"Chamber","name":"LV","Ep":0.1,"Ea":2,
        "Pext":3,"Vinit":30,"V0":10,"activation":"liang_ventricle"})");
    auto y = net.initial();
    const double initial_pressure = y.p.at(0);
    double peak = 0;
    for (int i = 1; i <= 80; ++i) {
        y = net.step(0.01*i,0.01,y);
        near(y.v.at(0), 30);
        peak = std::max(peak, y.p.at(0));
    }
    // Liang (2014), Eq. 5 retains a nonzero relaxation tail at the cycle boundary.
    const double tv = 0.714*(-0.33*0.8*0.8 + 0.69*0.8 + 0.029);
    const double tau = (30.2*std::exp(-75/81.2) + 31.4)/1000;
    near(y.p.at(0), 5 + 40*std::exp(-(0.8-tv)/tau));
    near(y.p.at(0), initial_pressure);
    check(peak > 40, "missing isovolumic contraction");
}

void cosine_pulse() {
    const auto n = Network(parse_config(R"({"hr":60,"modules":[
        {"type":"Chamber","name":"A","Vinit":14,"V0":4,"Pext":1,"Ep":0.15,"Ea":0.1,
        "activation":"cosine","start":0.92,"rise":0.045,"fall":0.045}]})"));
    const auto y = n.initial();
    near(y.p[0], 2.5 + 0.5*(1+std::cos(3.141592653589793*0.035/0.045)));
    near(n.step(0.965,0.001,y).p[0],3.5);
    near(n.step(0.5,0.001,y).p[0],2.5);
    near(n.step(1.0,0.001,y).p[0], y.p[0]);
    auto cfg = n.config();
    cfg.nodes[0].rise = 0;
    rejects([&] { (void)Network(cfg); }, "invalid timing");
}

Config rk_pair() {
    return parse_config(R"({"hr":60,"integrator":"rk4","modules":[
        {"type":"C","name":"A","C":1,"Vinit":6},
        {"type":"C","name":"B","C":1,"Vinit":2},
        {"type":"Orifice","name":"ab","from":"A","to":"B","CQ":2}]})");
}

void relative_l2() {
    auto cfg = parse_config(R"({"hr":60,"steps_per_cycle":2,"max_cycles":2,
        "cycle_norm":"relative_l2","modules":[
        {"type":"C","name":"A","C":1,"Vinit":6},
        {"type":"C","name":"B","C":1,"Vinit":2},
        {"type":"R","name":"ab","from":"A","to":"B","R":1}]})");
    // Implicit Euler halves the pressure drop every step. Each Q sample
    // in beat 1 is therefore four times the corresponding beat 2 sample.
    auto result = simulate(cfg);
    near(result.beat_error, 3.0);
    check(result.worst_channel == 4 && !result.converged, "expected Q_ab to dominate");
    rejects([] { parse_config(R"({"hr":60,"cycle_norm":"bad","modules":[
        {"type":"C","name":"A","C":1,"Vinit":6}]})"); }, "unknown cycle norm");
}

void consecutive_cycles() {
    const std::string yaml = R"(hr: 60
steps_per_cycle: 4
max_cycles: 6
modules:
  - {type: C, name: A, C: 1, Vinit: 6}
)";
    auto cfg = parse_yaml(yaml);
    const auto original = simulate(cfg);
    check(original.cycles == 2 && original.converged && original.stable_cycles == 1, "legacy stopping");
    for (bool l2 : {false,true}) {
        cfg = parse_yaml(yaml + "stable_cycles: 3\n");
        cfg.relative_l2 = l2;
        auto result = simulate(cfg);
        check(result.converged && result.cycles == 4 && result.stable_cycles == 3,
              "three comparisons require four beats");
        cfg.min_cycles = 6;
        result = simulate(cfg);
        check(result.converged && result.cycles == 6 && result.stable_cycles == 5,
              "count comparisons before minimum stopping time");
    }
    auto decay = parse_config(R"({"hr":60,"steps_per_cycle":2,"max_cycles":3,
        "stable_cycles":2,"tol":0.5,"modules":[
        {"type":"C","name":"A","C":1,"Vinit":6},
        {"type":"C","name":"B","C":1,"Vinit":2},
        {"type":"R","name":"ab","from":"A","to":"B","R":1}]})");
    // Peak norm of the flow difference is 1.5 on beat 2 and 0.375 on beat 3.
    const auto short_run = simulate(decay);
    check(!short_run.converged && short_run.stable_cycles == 1 &&
          short_run.beat_error < decay.tol, "insufficient streak at maximum cycles");
    for (const char* bad : {"0", "-1", "1.5", "true", "6", "'3'"})
        rejects([&] { (void)parse_yaml(yaml+"stable_cycles: "+bad+"\n"); }, "invalid stable_cycles");
    cfg.stable_cycles = 0;
    rejects([&] { (void)simulate(cfg); }, "zero streak in C++");
    cfg.stable_cycles = cfg.max_cycles;
    rejects([&] { (void)simulate(cfg); }, "unattainable streak in C++");
}

void orifice() {
    const Network net(rk_pair());
    auto y = net.initial();
    near(y.q.at(0), 4);
    // For two unit compliances, d(sqrt(Pa-Pb))/dt = -CQ until closure.
    for (int i = 1; i <= 20; ++i) {
        y = net.step(i*0.01, 0.01, y);
        near(y.q.at(0), 2*(2-2*i*0.01));
        near(total(y), 8);
    }
    std::swap(y.v[0], y.v[1]);
    const auto closed = net.step(0.21, 0.01, y);
    near(closed.q.at(0), 0);
    near(closed.v.at(0), y.v[0]);
}

void leaflet() {
    auto cfg = rk_pair();
    auto& edge = cfg.branches[0];
    edge.kp = 10;
    edge.stop = std::acos(0.5);
    edge.reference = std::acos(0.0);
    const Network net(cfg);
    const double h = 0.001;
    auto y = net.initial();
    near(y.q.at(0), 0);
    y.motion = {edge.stop-0.0001, 1};
    y = net.step(h, h, y);  // inelastic impact at 60 degrees
    near(y.motion.at(0), edge.stop);
    near(y.motion.at(1), 0);
    near(y.q.at(0), 0.5*std::sqrt(y.p[0]-y.p[1]));
    near(y.qforward.at(0), y.qmean.at(0));
    near(y.v[0], 6-h*y.qmean[0], 1e-12);
    std::swap(y.v[0], y.v[1]);
    y = net.step(2*h, h, y);
    check(y.q.at(0) < 0 && y.motion[0] < edge.stop && y.motion[1] < 0,
          "leaflet must allow backflow while closing");
    near(y.qforward.at(0), 0);
    check(y.qmean.at(0) < 0, "missing reverse integral");
    y.motion = {0.0001, -1};
    for (int i = 3; i <= 4; ++i) {
        y = net.step(i*h, h, y);
        near(y.motion.at(0), 0);
        near(y.motion.at(1), 0);
        near(y.q.at(0), 0);
        near(total(y), 8);
    }
    y.motion.clear();
    rejects([&] { net.step(5*h, h, y); }, "missing leaflet state");
    edge.min_angle = 0.4;
    for (bool bounded : {false, true}) {
        cfg.bounded_leaflet = bounded;
        Network leaky(cfg);
        auto z = leaky.initial();
        near(z.motion.at(0), edge.min_angle);
        std::swap(z.v[0], z.v[1]);
        z.motion = {edge.min_angle+0.0001, -1};
        z = leaky.step(h, h, z);
        near(z.motion[0], edge.min_angle);
        near(z.motion[1], 0);
        z = leaky.step(2*h, h, z);
        const auto ratio = (1-std::cos(edge.min_angle))/(1-std::cos(edge.reference));
        near(z.q.at(0), -edge.cq*ratio*ratio*std::sqrt(z.p[1]-z.p[0]));
        check(z.qmean[0] < 0, "closed leaky valve must admit reverse flow");
        near(total(z), 8);
    }
    edge.min_angle = edge.stop;
    rejects([&] { (void)Network(cfg); }, "leaflet lower stop must be below upper stop");
    edge.min_angle = -0.01;
    rejects([&] { (void)Network(cfg); }, "negative leaflet lower stop");
    edge.min_angle = 0;
    edge.stop = edge.reference + 0.1;
    rejects([&] { (void)Network(cfg); }, "leaflet limit above reference angle");
}

void contact_geometry() {
    auto cfg = rk_pair();
    auto& e = cfg.branches.front();
    e.kp = 1;
    e.stop = e.reference = 1;
    cfg.bounded_leaflet = true;
    const Network bounded(cfg);
    auto y = bounded.initial();
    y.motion = {0.99999, 10};
    const double h = 0.001;
    const auto capped = bounded.step(h,h,y);
    near(capped.motion[0], 1);
    near(capped.motion[1], 0);
    check(capped.qmean[0] <= 4, "stage area exceeded the geometric limit");
    cfg.bounded_leaflet = false;
    const auto historical = Network(cfg).step(h,h,y);
    check(historical.qmean[0] > 4, "unconstrained trial-stage check");
    near(total(capped), 8);
    rejects([] { parse_yaml("hr: 60\nintegrator: rk4\nleaflet_contact: unknown\n"
                            "modules: [{type: C, name: a, C: 1, Vinit: 1}]"); },
            "unknown leaflet_contact");
}

void diaphragm() {
    auto cfg = rk_pair();
    cfg.branches.clear();
    // A = 1 cm^2 sweeps 100 mL per metre. The chosen spring cancels the
    // incremental pressure force from that sweep, giving constant acceleration.
    const double force = 133.322 * 1e-4, h = 0.01;
    cfg.diaphragms.push_back({"kg","A","B",1,1e-4,200*force,0,0,0});
    const Network net(cfg);
    const auto y = net.step(h,h,net.initial());
    near(y.motion.at(1), -4*force*h, 1e-12);
    near(y.motion.at(0), -2*force*h*h, 1e-12);
    near(y.v.at(0), 6-100*y.motion[0], 1e-12);
    near(y.v.at(1), 2+100*y.motion[0], 1e-12);
    cfg.diaphragms[0].mass = 0;
    rejects([&] { (void)Network(cfg); }, "massless diaphragm");
}

void rk_examples(const path& examples) {
    // Numerical regressions at each example's specified beat and step length.
    // The simple KS square-root valve law amplifies rounding near zero
    // pressure drop. See docs/windows.md for the one-ULP sensitivity check.
    struct Case {
        const char* file;
        int cycle;
        bool periodic;
        double mean_ao, net_av;
        double stroke_tolerance = 1e-4;
    };
    const Case cases[] = {{"ks_simple.json",11,false,74.225251,56.452897,5e-4},
                          {"ks_full.json",  11,false,69.726880,52.561254},
                          {"sharma.json",   30,true, 93.928847,74.862074}};
    std::ostringstream discrepancies;
    for (const auto& ref : cases) {
        const auto cfg = load_config(examples / ref.file);
        const auto r = simulate(cfg);
        check(r.cycles == ref.cycle && r.converged == ref.periodic &&
              (r.beat_error < cfg.tol) == ref.periodic, std::string(ref.file) + " periodicity");
        near(r.volume_initial, 996.6);
        near(r.volume_max_drift, 0, 1e-8);
        const auto ao = index_of(cfg.nodes,"AO"), av = index_of(cfg.branches,"AV");
        double pressure = 0, stroke = 0;
        for (const auto& y : r.beat) {
            pressure += y.p.at(ao);
            stroke += r.dt*y.qmean.at(av);
        }
        auto compare = [&](const char* quantity, double value, double expected, double tol) {
            try {
                near(value, expected, tol);
            } catch (const std::runtime_error& error) {
                discrepancies << ref.file << ' ' << quantity << ": " << error.what() << '\n';
            }
        };
        compare("P_AO_mean_mmHg", pressure/r.beat.size(), ref.mean_ao, 1e-4);
        compare("AV_ml_per_beat", stroke, ref.net_av, ref.stroke_tolerance);
    }
    check(discrepancies.str().empty(), discrepancies.str());
}

void reverse_loss() {
    auto net = network(R"(
        {"type":"C","name":"A","C":1,"Vinit":5},
        {"type":"C","name":"B","C":1,"Vinit":10},
        {"type":"R","name":"ab","from":"A","to":"B","R":1,"K":0.25})");
    const auto y = net.step(0.1,0.1,net.initial());
    const double q = y.q.at(0);
    check(q < 0, "bidirectional resistance suppressed reverse flow");
    near(-5 - 0.2*q, q + 0.25*q*std::abs(q));
    near(y.p.at(0)-y.p.at(1), -5 - 0.2*q);
}

void floating_junctions() {
    rejects([] { network(R"(
        {"type":"C","name":"C","C":1,"Vinit":20},
        {"type":"Junction","name":"A"},{"type":"Junction","name":"B"},
        {"type":"R","name":"ab","from":"A","to":"B","R":1})"); },
        "resistive island without storage");
}

void junction() {
    auto net = network(R"(
        {"type":"C","name":"A","C":1,"Vinit":20},
        {"type":"C","name":"B","C":1,"Vinit":5},
        {"type":"Junction","name":"J"},
        {"type":"R","name":"in","from":"A","to":"J","R":1},
        {"type":"R","name":"out","from":"J","to":"B","R":2})");
    const auto j = index_of(net.config().nodes, "J");
    const auto start = net.initial();
    near(start.p.at(j), 15);
    const auto y = net.step(0.1,0.1,start);
    near(y.q.at(0), y.q.at(1));
    near(y.q.at(0), 15/3.2);
    near(y.v.at(j), 0);
}

void nonlinear_storage() {
    auto cfg=parse_yaml(R"(hr: 60
integrator: rk4
modules:
  - {type: C, name: A, C: 2, beta: 0.02, Vinit: 55, V0: 5, Pext: 3}
  - {type: Chamber, name: V, activation: cosine, Vinit: 60, Ea: 2, Ep: 0.1, start: 0, rise: 0.25, fall: 0.25, Pactive: 50}
)");
    Network net(cfg);
    auto y=net.initial();
    near(y.p[0],3+50*std::log(2.));
    near(y.p[1],6.);
    auto z=net.step(.25,.25,y);
    near(z.p[1],176.);
    cfg.nodes[0].vinit=105;
    rejects([&]{(void)Network(cfg);},"exponential storage limit");
    cfg.nodes[0].vinit=55;
    cfg.rk4=false;
    rejects([&]{(void)Network(cfg);},"nonlinear storage on backward Euler");
}

void prescribed_flow() {
    auto cfg=parse_yaml(R"(hr: 60
steps_per_cycle: 10
min_cycles: 2
max_cycles: 2
modules:
  - {type: Junction, name: I, Qsource: -2}
  - {type: R, name: E, from: I, to: V, R: 1, K: 2}
  - {type: C, name: V, C: 1, Vinit: 20}
)");
    auto y=Network(cfg).initial();
    near(y.p.at(0),10.,1.e-7);
    near(y.q.at(0),-2.,1.e-8);
    auto result=simulate(cfg);
    near(result.boundary_net_ml,-4.,1.e-7);
    near(result.beat.back().v.at(1),16.,1.e-7);
    cfg.nodes[1].qsource=1.;
    rejects([&]{(void)Network(cfg);},"external flow duplicated at storage");
}

void viscosity() {
    auto net = network(R"(
        {"type":"Chamber","name":"A","Ep":0.8,"Ea":0,"activation":"liang_atrium",
         "Vinit":30,"V0":5,"Pext":-1,"S":0.02,"Slope":0.0005},
        {"type":"C","name":"B","C":1,"Vinit":5},
        {"type":"RL","name":"ab","from":"A","to":"B","R":0.2,"L":0.01})");
    const double h = 0.01;
    const auto y = net.step(h,h,net.initial());
    const double p = y.p.at(0);
    near(p,-1 + 0.8*(y.v.at(0)-5) + (0.02 + 0.0005*p)*(y.v.at(0)-30)/h);
    near(p-y.p.at(1), (0.2 + 0.01/h)*y.q.at(0));
    near(total(y), 35);
}

void bed_swap(const path& examples) {
    const auto cfg = load_config(examples / "mixed.json");
    auto simple = cfg;
    replace_rcr_with_r(simple, "bed", "SV");
    check(cfg.nodes.size() == simple.nodes.size()+1, "RCR node not removed");
    check(cfg.branches.size() == simple.branches.size()+1, "RCR edges not merged");
    near(total(Network(cfg).initial()), total(Network(simple).initial()));
    const auto& r = simple.branches.at(index_of(simple.branches,"bed"));
    check(r.from=="SA" && r.to=="SV", "wrong bed ports");
    near(r.r, cfg.branches.at(index_of(cfg.branches,"bed.in")).r +
              cfg.branches.at(index_of(cfg.branches,"bed.out")).r);
    near(simple.nodes.at(index_of(simple.nodes,"SV")).vinit, 711);
    rejects([&] { replace_rcr_with_r(simple,"bed","SV"); }, "repeated bed replacement");
}

void examples_step(const path& examples) {
    struct Case { const char* file; std::size_t nodes, edges; };
    const Case cases[] = {{"mixed.json",10,10}, {"mixed_r.json",9,9},
                          {"liang_biv.json",16,17}, {"liang_fontan.json",15,16}};
    for (const auto& test : cases) {
        auto net = Network(load_config(examples / test.file));
        const auto& cfg = net.config();
        check(cfg.nodes.size()==test.nodes && cfg.branches.size()==test.edges, test.file);
        const auto before = net.initial();
        const double h = 0.001;
        const auto after = net.step(h,h,before);
        near(total(after),total(before));
        // Reconstruct volume changes independently from the named ports.
        auto predicted = before.v;
        for (std::size_t i=0; i<test.edges; ++i) {
            const auto& b = cfg.branches[i];
            const double q = after.q.at(i);
            if (b.valve) check(q >= 0, "backflow in " + b.name);
            predicted.at(index_of(cfg.nodes,b.from)) -= h*q;
            predicted.at(index_of(cfg.nodes,b.to)) += h*q;
        }
        for (std::size_t i=0; i<test.nodes; ++i) {
            check(std::isfinite(after.p.at(i)), "nonfinite " + cfg.nodes[i].name);
            near(after.v.at(i), predicted.at(i), 1e-12);
        }
    }
}

void regression(const path& examples) {
    // Last-beat references from the original Python solver at dt=1 ms.
    // These test the port, not the physiological calibration of the models.
    struct Reference {
        const char* file;
        int cycles;
        double volume, peak_ao, mean_ao, co;
    };
    const Reference cases[] = {
        {"mixed.json",        26, 1336, 104.2714690568, 89.4884387758, 5.3486791854},
        {"mixed_r.json",      26, 1336, 107.0040417125, 91.0693134191, 5.4430607880},
        {"liang_biv.json",    32, 1650, 104.2947568919, 81.1778255630, 5.4558217191},
        {"liang_fontan.json", 20, 1650,  70.9177606496, 56.1981504935, 3.4373986859}
    };
    for (const auto& ref : cases) {
        const auto cfg = load_config(examples / ref.file);
        const auto result = simulate(cfg);
        check(result.converged && result.cycles == ref.cycles && result.beat_error < cfg.tol,
              std::string(ref.file) + " periodicity");
        check(result.beat.size() == 800, "incomplete last beat");
        near(result.dt, 0.001, 1e-15);
        near(result.volume_initial, ref.volume);
        near(result.volume_max_drift, 0, 1e-9);

        const auto ao = index_of(cfg.nodes, "AO"), av = index_of(cfg.branches, "AV");
        double peak = 0, pressure = 0, flow = 0;
        const State* previous = nullptr;
        for (const auto& y : result.beat) {
            peak = std::max(peak, y.p.at(ao));
            pressure += y.p.at(ao);
            flow += y.q.at(av);
            near(total(y), ref.volume, 1e-9);
            std::vector<double> net_in(cfg.nodes.size(), 0);
            for (std::size_t j = 0; j < cfg.branches.size(); ++j) {
                const auto& b = cfg.branches[j];
                const double q = y.q.at(j);
                if (b.valve) check(q >= 0, "backflow in " + b.name);
                net_in.at(index_of(cfg.nodes, b.to)) += q;
                net_in.at(index_of(cfg.nodes, b.from)) -= q;
            }
            // Adjacent beats differ up to the periodicity tolerance. Do not wrap
            // the final sample around to stand in for a missing t=0 state.
            if (previous) {
                for (std::size_t i = 0; i < net_in.size(); ++i)
                    near(y.v.at(i) - previous->v.at(i), result.dt*net_in[i], 1e-11);
            }
            previous = &y;
        }
        const auto count = static_cast<double>(result.beat.size());
        near(peak, ref.peak_ao, 1e-7);
        near(pressure/count, ref.mean_ao, 1e-7);
        near(0.06*flow/count, ref.co, 1e-8);

        if (std::string(ref.file) == "mixed_r.json") {
            auto swapped = load_config(examples / "mixed.json");
            replace_rcr_with_r(swapped, "bed", "SV");
            const auto alt = simulate(swapped);
            check(alt.converged && alt.cycles == result.cycles, "bed swap periodicity");
            const auto a = index_of(swapped.nodes, "AO"), b = index_of(swapped.branches, "AV");
            for (std::size_t i = 0; i < result.beat.size(); ++i) {
                near(alt.beat.at(i).p.at(a), result.beat[i].p.at(ao), 1e-7);
                near(alt.beat.at(i).q.at(b), result.beat[i].q.at(av), 1e-6);
            }
        }
    }
}

void yaml_cases(const path& examples) {
    for (const auto* name : {"mixed", "mixed_r", "liang_biv", "liang_fontan",
                             "ks_simple", "ks_full", "sharma"}) {
        const Network a(load_config(examples / (std::string(name) + ".yaml")));
        const Network b(load_config(examples / (std::string(name) + ".json")));
        check(a.config().title == b.config().title, "YAML title");
        const double dt = 60.0/a.config().hr/a.config().steps_per_cycle;
        const auto x = a.step(dt,dt,a.initial());
        const auto y = b.step(dt,dt,b.initial());
        for (auto member : {&State::p, &State::v, &State::q, &State::motion, &State::qmean}) {
            check((x.*member).size() == (y.*member).size(), "YAML dimensions");
            for (std::size_t i=0; i<(x.*member).size(); ++i)
                near((x.*member)[i],(y.*member)[i],1e-9);
        }
    }
    const std::string prefix = "hr: 60\nmodules:\n  - {type: C, name: A, C: 1.0e-3, Vinit: 1}\n";
    near(Network(parse_yaml(prefix)).initial().p[0], 1000);
    for (const auto* tail : {"hr: 90", "max_cycles: 2.5", "tol: .nan", "tol: '0.1'",
                             "unknown: 1", "---\nhr: 70", "  - {name: B, name: C}",
                             "  - &a {name: *a}", "  - {name: C, type: C, C: null, Vinit: 1}"})
        rejects([&] { parse_yaml(prefix+tail); }, tail);
}

void pressure_boundary() {
    auto cfg = parse_yaml(R"(hr: 60
steps_per_cycle: 100
max_cycles: 2
modules:
  - {type: Pressure, name: Source, P: 10}
  - {type: R, name: inlet, from: Source, to: A, R: 1}
  - {type: C, name: A, C: 1, Vinit: 4}
  - {type: R, name: outlet, from: A, to: Sink, R: 1}
  - {type: Pressure, name: Sink, P: 2}
)");
    for (bool rk : {false, true}) {
        cfg.rk4 = rk;
        for (double start : {4.0, 8.0}) {
            cfg.nodes[1].vinit = start;
            const auto result = simulate(cfg);
            const auto& last = result.beat.back();
            const double exact = 6 + (start-6)*(rk ? std::exp(-4.) : std::pow(1.02,-200));
            near(last.v[1], exact, 2e-9);
            near(last.p[0], 10);
            near(last.p[2], 2);
            near(last.v[0]+last.v[2], 0);
            near(result.boundary_net_ml, exact-start, 2e-9);
            near(result.volume_max_drift, 0, 1e-11);
        }
    }
    auto stiff = cfg;
    stiff.branches[0].valve = true;
    stiff.branches[0].r = .001;
    rejects([&] { simulate(stiff); }, "unstable conducting diode with RK4");
    cfg.diaphragms.push_back({"D", "Source", "A", 1, 1, 0, 0, 0, 0});
    rejects([&] { (void)Network(cfg); }, "mechanics on pressure boundary");
    rejects([] { network(R"({"type":"Pressure","name":"X","Vinit":1,"P":0})"); }, "reservoir storage");
}

void mynard_valve() {
    // A fully open valve under constant positive pressure has the solution
    // q(t) = A*u_inf*tanh(u_inf*t/(2*length)).
    auto cfg = parse_yaml(R"(hr: 75
integrator: rk4
modules:
  - {type: Pressure, name: A, P: 3}
  - {type: Pressure, name: B, P: 2}
  - {type: MynardValve, name: Test, from: A, to: B, Amax: 4, Amin: 0, length: 1.5, Kvo: 0.02, Kvc: 0.04, rho: 1.06, zeta0: 1}
)");
    const double dt = 0.0001, velocity = std::sqrt(2*1333.22/1.06);
    for (int mode : {0,1,2}) {
        auto& w = *cfg.branches[0].dynamic_valve;
        w.zeta0 = mode == 1 ? 0 : 1;
        cfg.nodes[0].pext = mode == 2 ? 1 : 3;
        Network net(cfg);
        auto state = net.initial();
        for (int i=1; i<=2000; ++i) {
            const double t = dt*i;
            state = net.step(t,dt,state);
            if (mode == 0) {
                near(state.motion.at(0),1);
                near(state.q[0],4*velocity*std::tanh(velocity*t/3),1e-8);
            } else if (mode == 1) {
                near(state.motion.at(0),1-std::exp(-0.02*1333.22*t),1e-9);
                check(state.q[0] >= 0,"forward flow during opening");
            } else {
                near(state.motion.at(0),std::exp(-0.04*1333.22*t),1e-9);
                check(state.q[0] < 0,"signed closing flow");
            }
        }
    }
    cfg.branches[0].dynamic_valve->zeta0 = 0;
    cfg.branches[0].qinit = 5;
    rejects([&] { (void)Network(cfg); }, "nonzero flow through closed valve");
    cfg.branches[0].qinit = 0;
    cfg.rk4 = false;
    rejects([&] { (void)Network(cfg); }, "MynardValve on implicit path");
}

void invalid_inputs() {
    rejects([] { parse_config("{"); }, "malformed JSON");
    rejects([] { parse_config(R"({"hr":75,"hr":70,"modules":[{"type":"C","name":"A","C":1,"Vinit":1}]})"); },
            "duplicate key");
    rejects([] { network(R"({"type":"C","name":"A","C":"1","Vinit":2})"); }, "numeric string");
    rejects([] { network(R"({"type":"C","name":"A","C":1,"Vinit":2,"unused":0})"); }, "unknown field");
    rejects([] { network(R"({"type":"C","name":"A","C":0,"Vinit":2})"); }, "zero C");
    rejects([] { network(R"({"type":"C","name":"A","C":1,"Vinit":1},
        {"type":"C","name":"A","C":1,"Vinit":2})"); }, "duplicate storage");
    rejects([] { network(R"({"type":"C","name":"A","C":1,"Vinit":1},
        {"type":"R","name":"ab","from":"A","to":"B","R":1})"); }, "missing endpoint");
    auto net = network(R"({"type":"C","name":"A","C":1,"Vinit":1})");
    rejects([&] { net.step(0.1,0.0,net.initial()); }, "zero step size");
    auto cfg = rk_pair();
    cfg.rk4 = false;
    rejects([&] { (void)Network(cfg); }, "orifice with backward Euler");
    cfg.rk4 = true;
    cfg.nodes[0].s = 0.1;
    auto state=Network(cfg).initial();
    near(state.p[0],6-.1*state.q[0]);
    cfg.nodes[0].s = -1;
    rejects([&] { (void)Network(cfg); }, "negative viscosity");
}

void viscous_rk4() {
    auto cfg=parse_config(R"({"hr":60,"integrator":"rk4","modules":[
        {"type":"C","name":"A","C":1,"Vinit":13},
        {"type":"Junction","name":"J"},
        {"type":"Pressure","name":"B","P":0},
        {"type":"R","name":"r1","from":"A","to":"J","R":0.4},
        {"type":"R","name":"r2","from":"J","to":"B","R":0.6}]})");
    cfg.nodes[0].s=.2;
    cfg.nodes[0].slope=.01;
    const Network net(cfg);
    auto error=[&](int n) {
        auto y=net.initial();
        near(y.p[0],10);
        double loss=0;
        for (int i=1;i<=n;++i) {
            y=net.step(double(i)/n,1./n,y);
            near(y.q[0],y.q[1]);
            near(y.p[0],y.v[0]-(.2+.01*y.p[0])*y.q[0]);
            loss+=y.qmean[0]/n;
        }
        near(y.v[0]+loss,13);
        return std::abs(1.2*std::log(10/y.p[0])+.02*(10-y.p[0])-1);
    };
    check(error(8)>14*error(16) && error(32)<1e-8,"viscous RK4 refinement");
    auto valve=parse_config(R"({"hr":60,"integrator":"rk4","modules":[
        {"type":"Pressure","name":"A","P":0},
        {"type":"Pressure","name":"B","P":2},
        {"type":"Valve","name":"V","from":"A","to":"B","R":1,"L":1,"Qinit":1}]})");
    const Network gated(valve);
    auto y=gated.initial();
    for(int i=1;i<=80;++i) {
        y=gated.step(.01*i,.01,y);
        if(i==10)near(y.q[0],3*std::exp(-.1)-2);
        check(y.q[0]>=0 && y.qmean[0]>=0,"inertial valve reverse flow");
    }
    near(y.q[0],0);
}
} // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
    if (argc != 2) {
        std::cerr << "Expected path to examples directory\n";
        return 2;
    }
    int failures = 0;
    const auto run = [&](const char* name, auto test) {
        try {
            test();
            std::cout << "PASS " << name << '\n';
        } catch (const std::exception& e) {
            std::cerr << "FAIL " << name << ": " << e.what() << '\n';
            ++failures;
        }
    };
    run("two-storage decay", decay);
    run("RC/RCL/RLC", inlet_storage);
    run("RCR", rcr);
    run("inertial valve", inertial_valve);
    run("sealed chamber", sealed_chamber);
    run("periodic cosine activation", cosine_pulse);
    run("beatwise relative L2", relative_l2);
    run("consecutive periodic returns", consecutive_cycles);
    run("RK4 viscous constraints",viscous_rk4);
    run("RK4 orifice", orifice);
    run("leaflet contacts and backflow", leaflet);
    run("RK4 contact geometry", contact_geometry);
    run("diaphragm coupling", diaphragm);
    run("signed quadratic loss", reverse_loss);
    run("floating junctions", floating_junctions);
    run("algebraic junction", junction);
    run("signed junction supply", prescribed_flow);
    run("exponential compliance and active pressure", nonlinear_storage);
    run("viscoelastic chamber", viscosity);
    run("RCR replacement", [&] { bed_swap(argv[1]); });
    run("four example networks", [&] { examples_step(argv[1]); });
    run("periodic examples and bed swap", [&] { regression(argv[1]); });
    run("RK4 literature examples", [&] { rk_examples(argv[1]); });
    run("YAML configuration", [&] { yaml_cases(argv[1]); });
    run("prescribed pressure and open-loop balance", pressure_boundary);
    run("Mynard valve analytic pressure step", mynard_valve);
    run("input rejection", invalid_inputs);
    return failures ? 1 : 0;
}
