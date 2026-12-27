#include <eoncardio0d/cardio.hpp>
#include <eoncardio0d/stenosis.hpp>
#include <eoncardio0d/vessel.hpp>

#include <cmath>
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
    const auto rk = model + "integrator: rk4\n";
    if (parse_yaml(rk + "rk4_substeps: 7").rk4_substeps != 7 ||
        parse_yaml(rk).rk4_substeps != 1)
        throw std::runtime_error("Lost RK4 substep count");
    for (const auto* count : {"0", "-1", "2.0", "'2'", "2147483648"})
        rejects([&] { parse_yaml(rk + "rk4_substeps: " + count); }, "rk4_substeps");
    rejects([&] { parse_yaml(model + "integrator: backward_euler\nrk4_substeps: 1"); },
            "rk4_substeps");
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

void analytic_walls() {
    const auto yaml=parse_yaml(R"(hr: 60
integrator: rk4
duration_s: 2
total_steps: 400
modules:
- type: Chamber
  name: S
  activation: fourier
  Ep: 2
  Ea: 3
  V0: -1
  Vinit: 3
  wave_period_s: 1
  cutoff_s: 0.75
  harmonics: [[5,0],[2,3],[-1,0.5]]
  Pext: 2
  Pext_amp: -4
  Pext_period_s: 2
- {type: Chamber, name: A, activation: additive_cosine, Ea: 4, A: 2, B: 0.5,
   V0: 1, Vinit: 3, start: 0.75, duration_s: 0.5, Pext: 1}
- {type: C, name: T, C: 2, Vinit: 7, V0: 1, Pext: 2, Pext_amp: -4, Pext_period_s: 2}
)");
    const auto json=parse_config(R"({"hr":60,"integrator":"rk4","duration_s":2,"total_steps":400,
        "modules":[{"type":"Chamber","name":"S","activation":"fourier","Ep":2,"Ea":3,"V0":-1,
                    "Vinit":3,"wave_period_s":1,"cutoff_s":0.75,"harmonics":[[5,0],[2,3],[-1,0.5]],
                    "Pext":2,"Pext_amp":-4,"Pext_period_s":2}]})");
    auto close=[](double a,double b) {
        if (!(std::abs(a-b)<1e-11)) throw std::runtime_error("Incorrect analytic pressure law");
    };
    const double pi=std::acos(-1.);
    for (const auto& c : {yaml,json}) {
        const auto& f=c.nodes.at(0).pressure_law;
        for (const double t : {0.,.125,.25,.5,.75,.875,1.,1.125,2.}) {
            const double s=2*pi*std::fmod(t,1.);
            const double e=2+(std::fmod(t,1.)<=.75 ?
                3*(5+2*std::cos(s)+3*std::sin(s)-std::cos(2*s)+.5*std::sin(2*s)) : 0.);
            close(f(t,3).pressure_mmhg,2*std::cos(pi*t)+4*e);
            close(f(t,3).tangent_mmhg_per_ml,e);
        }
    }
    const auto& a=yaml.nodes.at(1).pressure_law;
    for (double t : {0.,.125,.25,.5,.75,.875,1.}) {
        const double e=t==.125 || t==.875 ? 2 : (t==0 || t==1 ? 4 : 0);
        close(a(t,3).pressure_mmhg,1+2*e+2*std::expm1(1.));
        close(a(t,3).tangent_mmhg_per_ml,e+std::exp(1.));
    }
    close(yaml.nodes[2].pressure_law(1,7).pressure_mmhg,1);
    close(yaml.nodes[2].pressure_law(1,7).tangent_mmhg_per_ml,.5);

    const std::string root="hr: 60\nintegrator: rk4\nmodules:\n";
    const std::string law="- {type: Chamber, name: X, activation: fourier, Ep: 0, Ea: 1, "
                          "Vinit: 1, wave_period_s: 1, harmonics: ";
    for (const auto& bad : {"[]","3","[[1]]","[[1,1,2]]","[[1,'0']]","[[true,0]]","[[1,0],[[],1]]"})
        rejects([&]{parse_yaml(root+law+bad+"}");},"modules[0]");
    rejects([&]{parse_yaml(root+law+"[[1,2]]}");},"constant term");
    rejects([&]{parse_yaml(root+law+"[[1,0]], tangent: auto}");},"tangent");
    const auto signed_wall=parse_yaml(root+law+"[[-1,0]], tangent: signed}");
    close(Network(signed_wall).initial().p[0],-1);
    const auto ordinary=parse_yaml(root+law+"[[-1,0]]}");
    bool caught=false;
    try { (void)Network(ordinary).initial(); }
    catch (const std::domain_error&) { caught=true; }
    if (!caught) throw std::runtime_error("Unsigned negative wall tangent");
    const auto tank="- {type: C, name: T, Vinit: 3, C: 1, Pext_amp: -4, Pext_period_s: ";
    rejects([&]{parse_yaml(root+tank+"2}");},"Pext_period_s");
    rejects([&]{parse_yaml(root+tank+"0}");},"Pext_period_s");
    rejects([&]{parse_yaml("hr: 60\nmodules:\n"+law+"[[1,0]]}");},"RK4");
    close(parse_yaml(root+tank+"0.5}").nodes[0].pressure_law(.25,3).pressure_mmhg,-1);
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
    auto driven = cfg;
    driven.boundaries = {{"bed", BoundaryKind::injection, {{0,0},{1,0}}}};
    check(driven, "driven storage");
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

void passive_offsets() {
    const std::string prefix = "hr: 60\nintegrator: rk4\nmodules:\n"
        " - {type: Chamber, name: LV, Ees: 1.8, A: 0.064, B: 0.033, Pext: -1,"
        " Pdiastolic: 2.564, Vinit: 104, V0: 4, start: 0, activation: ";
    for (const auto* timing : {"mixed_cosine, rise: 0.25, fall: 0.25}",
                               "cosine_exp, Tmax: 0.25, transition: 0.30, tau: 0.04}"}) {
        auto cfg = parse_yaml(prefix + timing);
        const Network net(cfg);
        auto y = net.initial();
        // Thiel et al. A1, measured relative to V0 and Pext here.
        const double pd = .064*std::exp(3.3)+2.5;
        const auto check = [](double p, double wanted) {
            if (!(std::abs(p-wanted) < 1e-10)) throw std::runtime_error("Wrong diastolic offset");
        };
        check(y.p.at(0), pd-1);
        y = net.step(.125, .125, y);
        check(y.p.at(0), .5*(180+pd)-1);
        y = net.step(.25, .125, y);
        check(y.p.at(0), 179);
        cfg.nodes[0].passive_offset = std::numeric_limits<double>::infinity();
        rejects([&] { Network invalid(cfg); }, "mixed chamber");
    }
    Config plain;
    plain.nodes = {{"S", Activation::passive, 1, 0, 2}};
    plain.nodes[0].passive_offset = 1;
    rejects([&] { Network invalid(plain); }, "passive exponential");
}

void waveforms() {
    const std::string prefix = "hr: 60\nmodules: [{type: Pressure, name: a, P: 0}]\nboundaries:\n";
    const auto model = parse_yaml(prefix + "  - {name: a, kind: pressure, samples: [[0, 4], [1, 4]]}");
    if (Network(model).initial().p.at(0) != 4) throw std::runtime_error("Dropped boundary data");
    const auto abs = parse_yaml(prefix + "  - {name: a, clock: absolute, kind: pressure, samples: [[2,4],[3,9]]}");
    if (Network(abs).initial().p.at(0) != 4 || abs.boundaries.at(0).clock != BoundaryClock::absolute)
        throw std::runtime_error("Dropped absolute boundary");
    const auto fixed = parse_config(R"({"hr":60,"modules":[{"type":"Pressure","name":"a","P":0}],
        "boundaries":[{"name":"a","clock":"periodic","kind":"pressure","samples":[[0,4],[1,4]]}]})");
    if (fixed.boundaries.at(0).clock != BoundaryClock::periodic)
        throw std::runtime_error("Dropped periodic boundary");
    for (const auto* invalid : {"  - {name: a, kind: pressure, samples: [[0,'4'],[1,4]]}",
                                "  - {name: a, kind: pressure, clock: once, samples: [[0,4],[1,4]]}",
                                "  - {name: a, kind: pressure, samples: [[0,4],[1,4]], extra: 1}",
                                "  - {name: a, kind: pressure, samples: [], samples: [[0,4],[1,4]]}",
                                "  - {name: a, kind: pressure}",
                                "  - {name: a, kind: pressure, samples: [[0,.inf],[1,4]]}",
                                "  - &a {name: a, kind: pressure, samples: [*a, *a]}"})
        rejects([&] { parse_yaml(prefix + invalid); }, "boundaries[0]");
    rejects([&] { parse_yaml(prefix + "  []\nboundaries: []"); }, "duplicate key");
}

void stenosis() {
    // Independently form Eq. (3) in CGS, including the area change.
    constexpr double pi = 3.14159265358979323846;
    const double area = pi*.2*.2, throat = pi*.05*.05, ratio = area/throat;
    const double kv = 32*(.83*.6+1.64*.1)/.4*ratio*ratio;
    const double r = 4*kv*.035/(pi*.4*.4*.4*1333.22);
    const double k = .5*1.06*1.52*std::pow((ratio-1)/area,2)/1333.22;
    const double l = 1.06*1.2*.6/(area*1333.22);
    const auto cfg = parse_yaml(R"(hr: 60
modules:
  - {type: Pressure, name: a, P: 100}
  - {type: Pressure, name: b, P: 98}
  - {type: Stenosis, name: plaque, from: a, to: b, diameter_m: .004,
     length_m: .006, diameter_reduction: .75, density_kg_m3: 1060,
     viscosity_pa_s: .0035, R_series: 3, Qinit: -2}
)");
    const auto& e = cfg.branches.at(0);
    if (cfg.nodes.size()!=2 || e.from!="a" || e.to!="b" || e.valve ||
        std::abs(e.r-3-r)>r*1.e-12 || std::abs(e.k-k)>k*1.e-12 ||
        std::abs(e.l-l)>l*1.e-12 || Network(cfg).initial().q.at(0)!=-2.)
        throw std::runtime_error("Stenosis expansion or units");
    for (double fraction : {0.,-1.,1.,75.,std::numeric_limits<double>::quiet_NaN()})
        rejects([&]{ stenosis_parameters({.006,.004,fraction,1060,.0035}); }, "diameter_reduction");
    for (double size : {0.,1e-200,1e150,-.005,std::numeric_limits<double>::infinity()})
        rejects([&]{ stenosis_parameters({.006,size,.5,1060,.0035}); }, "parameters");
    const auto mild = stenosis_parameters({.006,.004,1.e-17,1060,.0035});
    if (!(mild.quadratic_loss>0)) throw std::runtime_error("Lost small contraction");
}

void vessel() {
    // Independent calculation in cm, g, s. 1 mmHg = 1333.22 dyn/cm².
    constexpr double pi = 3.14159265358979323846;
    const double area = pi*.2*.2, volume = 12*area;
    const double r = 8*.04*12/(pi*std::pow(.2,4)*1333.22);
    const double l = 1.06*12/(area*1333.22);
    const double c = 3*pi*std::pow(.2,3)*12*1333.22/(2*4e6*.02);
    const auto cfg = parse_yaml(R"(hr: 60
modules:
  - {type: UniformVessel, name: tube, from: a, to: b, length_m: .12, radius_m: .002,
     wall_m: .0002, young_pa: 400000, density_kg_m3: 1060, viscosity_pa_s: .004,
     Pref: 80, Pinit: 90, Pext: 5, Qinit: -2}
  - {type: Pressure, name: b, P: 80}
)");
    auto relative = [](double x, double y) {
        if (!(std::abs(x-y) < 1e-12*std::abs(y))) throw std::runtime_error("UniformVessel units");
    };
    relative(cfg.branches.at(0).r, r);
    relative(cfg.branches.at(0).l, l);
    relative(cfg.branches.at(0).qinit, -2);
    relative(cfg.nodes.at(0).ep, 1/c);
    relative(cfg.nodes.at(0).v0, volume-80*c);
    relative(cfg.nodes.at(0).vinit, volume+5*c);
    relative(Network(cfg).initial().p[0], 90);
    for (double radius : {0., -1., 1e-120, std::numeric_limits<double>::infinity()})
        rejects([&] { vessel_parameters({.12, radius, .0002, 4e5, 1060, .004}); }, "parameter");
}
} // namespace

int main() try {
    document_types();
    analytic_walls();
    passive_offsets();
    waveforms();
    vessel();
    stenosis();
    replacement_guards();
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
