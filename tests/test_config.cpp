#include <eoncardio0d/cardio.hpp>

#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>

namespace {
using namespace eon::cardio;

template<class F>
void rejects(F run, const std::string& expected) {
    try {
        run();
    } catch (const std::invalid_argument& e) {
        if (std::string(e.what()).find(expected) != std::string::npos) return;
        throw std::runtime_error("Unexpected error: " + std::string(e.what()));
    }
    throw std::runtime_error("Expected rejection: " + expected);
}

void document_types() {
    const auto yaml = parse_yaml(R"(hr: 60
steps_per_cycle: 04
modules:
  - {type: C, name: &id 007, C: 2.5e-1, Vinit: 1}
  - {type: Pressure, name: sink, P: 0}
  - {type: R, name: drain, from: *id, to: sink, R: 2}
)");
    const auto json = parse_config(R"({"hr":60,"steps_per_cycle":4,"modules":[
        {"type":"C","name":"007","C":0.25,"Vinit":1},
        {"type":"Pressure","name":"sink","P":0},
        {"type":"R","name":"drain","from":"007","to":"sink","R":2}]})");
    for (const auto* cfg : {&yaml, &json}) {
        if (cfg->steps_per_cycle != 4 || cfg->nodes.at(0).name != "007" ||
            cfg->branches.at(0).from != "007" || cfg->nodes.at(0).ep != 4)
            throw std::runtime_error("Schema lost an identifier or numeric type");
    }

    const std::string model = "hr: 60\nmodules: [{type: C, name: A, C: 1, Vinit: 1}]\n";
    for (const auto* count : {"2.0", "!!float 2", "'2'", "2147483648"})
        rejects([&] { parse_yaml(model + "steps_per_cycle: " + count); }, "steps_per_cycle");
    rejects([&] { parse_yaml(model + "modules: []"); }, "duplicate key");
    rejects([&] { parse_yaml(model + "tol: !custom 0.1"); }, "tol");
    rejects([&] { parse_yaml(model + "tol: !!int 0.1"); }, "tol");
    rejects([&] { parse_yaml(model + "tol: !!str 0.1"); }, "tol");
    rejects([] { parse_yaml("hr: 60\nmodules: [{type: C, name: A, C: '2', Vinit: 1}]"); },
            "modules[0]: C");
    rejects([] { parse_config(R"({"hr":60,"steps_per_cycle":2.0,"modules":[{}]})"); },
            "steps_per_cycle");
    rejects([] { parse_config(R"({"hr":60,"modules":[{"type":"C","name":7,"C":2,"Vinit":1}]})"); },
            "modules[0]: name");
    rejects([] { parse_config(std::string(40, '[') + "0" + std::string(40, ']')); }, "invalid JSON");
}

void replacement_guards() {
    const auto cfg = parse_yaml(R"(hr: 60
integrator: rk4
modules:
  - {type: Pressure, name: source, P: 10}
  - {type: C, name: sink, C: 1, Vinit: 3}
  - {type: RCR, name: bed, from: source, to: sink, Rp: 1, C: 1, Vinit: 4, Rd: 2}
)");
    auto check = [](Config& c, const char* error) {
        rejects([&] { replace_rcr_with_r(c, "bed", "sink"); }, error);
        if (c.nodes.size() != 3 || c.nodes[1].vinit != 3 || c.branches.at(0).name != "bed.in" ||
            c.branches.at(0).to != "bed" || c.branches.at(1).name != "bed.out")
            throw std::runtime_error("Failed replacement modified the input model");
    };
    auto nonlinear = cfg;
    nonlinear.nodes.back().beta = .01;
    check(nonlinear, "invalid RCR");
    auto cuff = cfg;
    cuff.branches[0].cuff_resistor = true;
    check(cuff, "invalid RCR");
    auto coupled = cfg;
    coupled.diaphragms.push_back({"joint", "sink", "bed", 1, 1, 0, 0, 0, 0});
    check(coupled, "diaphragm port");
    auto collision = cfg;
    collision.branches.push_back({"Q_bed", "source", "sink", 1});
    check(collision, "conflict");
    auto overflow = cfg;
    overflow.branches[0].r = overflow.branches[1].r = std::numeric_limits<double>::max();
    check(overflow, "overflow");
    auto overfill = cfg;
    overfill.nodes[1].beta = .2;  // 3 mL is valid, the combined 7 mL is not.
    check(overfill, "overfills reservoir");
    auto coronary = cfg;
    add_coronary_layer(coronary, {"inner", "source", "sink", "heart", "LV",
        .5, 0, 1, 1, 1, 1, 10, 1, 1, 1, 1});
    rejects([&] { replace_rcr_with_r(coronary, "bed", "inner.a"); }, "coronary layer");
}
} // namespace

int main() try {
    document_types();
    replacement_guards();
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
