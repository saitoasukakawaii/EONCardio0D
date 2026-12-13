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
}
} // namespace

int main(int argc, char** argv) {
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
    run("signed quadratic loss", reverse_loss);
    run("floating junctions", floating_junctions);
    run("algebraic junction", junction);
    run("viscoelastic chamber", viscosity);
    run("RCR replacement", [&] { bed_swap(argv[1]); });
    run("four example networks", [&] { examples_step(argv[1]); });
    run("input rejection", invalid_inputs);
    return failures ? 1 : 0;
}
