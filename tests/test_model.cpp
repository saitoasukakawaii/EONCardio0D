#include <eoncardio0d/core.hpp>

#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <utility>

namespace {
using namespace eon::cardio;

template<class Error = std::invalid_argument, class F>
void rejects(const char* reason, F action) {
    try {
        action();
    } catch (const Error&) {
        return;
    }
    throw std::runtime_error(std::string("Accepted ") + reason);
}

void direct_assembly() {
    Config cfg;
    cfg.nodes = {{"A", Activation::passive, 1, 0, 4}, {"J", Activation::junction},
                 {"K", Activation::junction}, {"B", Activation::pressure}};
    cfg.branches = {{"in", "A", "J", 1}, {"mid", "J", "K", 1}, {"out", "K", "B", 2}};
    for (bool rk4 : {false, true}) {
        cfg.rk4 = rk4;
        if (std::abs(Network(cfg).initial().q.at(1) - 1) > 1e-9)
            throw std::runtime_error("Incorrect junction pressure references");
        auto floating = cfg;
        floating.branches = {cfg.branches[1]};
        rejects("a floating pair of junctions", [&] { (void)Network(floating); });
    }
    auto bad = cfg;
    bad.nodes[0].activation = static_cast<Activation>(999);
    rejects("an unknown activation", [&] { (void)Network(bad); });
    bad = cfg;
    bad.nodes[0].ks = 0.1;
    rejects("Mynard coefficients on passive storage", [&] { (void)Network(bad); });
    bad = cfg;
    bad.nodes[0].m2 = std::numeric_limits<double>::quiet_NaN();
    rejects("nonfinite unused Hill parameter", [&] { (void)Network(bad); });
    bad = cfg;
    bad.branches[1].name = "Q_in";
    rejects("aliased flow columns", [&] { (void)Network(bad); });
    cfg.diaphragms.push_back({"D", "A", "J", 1, 1e-4, 1, 0, 0, 0});
    rejects("diaphragm on a zero-volume junction", [&] { (void)Network(cfg); });
}

void restart() {
    Config cfg;
    cfg.rk4 = true;
    cfg.nodes = {{"A", Activation::passive, 1, 0, 4}, {"B", Activation::pressure}};
    cfg.branches = {{"R", "A", "B", 1}};
    const Network rk(cfg);
    const auto first = rk.step(0.1, 0.1, rk.initial());
    cfg.rk4 = false;
    const auto next = Network(cfg).step(0.2, 0.1, first);
    if (!next.qmean.empty() || !next.qforward.empty() ||
        std::abs(first.v[0] - next.v[0] - 0.1*next.q[0]) > 1e-10)
        throw std::runtime_error("Backward Euler retained a previous RK4 flow integral");

    // A solved pressure residual alone is insufficient when 1 - slope*dV/dt = 0.
    cfg.nodes[0].vinit = 0;
    cfg.nodes[0].slope = 1;
    cfg.branches = {{"RL", "B", "A", 1, 1, 0, 1}};
    for (bool rk4 : {false, true}) {
        cfg.rk4 = rk4;
        const Network net(cfg);
        rejects<std::runtime_error>("singular viscosity branch", [&] { (void)net.initial(); });
    }
}

void mechanics() {
    Config cfg;
    cfg.rk4 = true;
    cfg.nodes = {{"A", Activation::passive, 1, 0, 4}, {"B", Activation::passive, 1, 0, 4}};
    cfg.branches = {{"dynamic", "A", "B"}, {"leaf", "A", "B"}};
    cfg.branches[0].dynamic_valve = MynardValve{4, 0, 1, 0.02, 0.04, 1.06, 0};
    auto& leaf = cfg.branches[1];
    leaf.kp = leaf.cq = leaf.stop = leaf.reference = 1;
    leaf.min_angle = 0.1;
    cfg.diaphragms.push_back({"D", "A", "B", 1, 1e-4, 1, 0, 0, 0});
    const Network net(cfg);
    auto y = net.initial();
    if (y.motion.size() != 5 || y.motion[0] != leaf.min_angle || y.motion[4] != 0)
        throw std::runtime_error("Wrong mechanical state order");
    auto advance = [&] { (void)net.step(1e-4, 1e-4, y); };
    advance();
    y.q[0] = 1;
    rejects("flow through a closed zero-area valve", advance);
    y.q[0] = 0;
    y.motion[0] = 0;
    rejects("leaflet below its lower stop", advance);
    y.motion[0] = 1.01;
    rejects("leaflet above its upper stop", advance);
    y.motion.pop_back();
    rejects("truncated mechanical state", advance);
}

Config heart() {
    Config cfg;
    cfg.rk4 = true;
    for (const char* name : {"LA", "RA", "LV", "RV"}) {
        Node n{name, Activation::mynard, 1, 0, 100};
        n.tau1 = n.tau2 = 0.1;
        n.m1 = n.m2 = n.kappa = 2;
        cfg.nodes.push_back(n);
    }
    cfg.hearts.push_back({"heart", "LA", "LV", "RA", "RV", 0, 500, 40, 0});
    return cfg;
}

void prescribed_atrium() {
    auto cfg = heart();
    cfg.hr = 60;
    cfg.nodes[0].ks = .001;
    cfg.nodes.push_back({"AO", Activation::passive, 2, 0, 125});
    cfg.branches = {{"assist","LA","AO"}};
    cfg.branches[0].prescribed_flow = true;
    cfg.boundaries = {{"assist",BoundaryKind::transfer,{{0,8},{.25,12},{1,8}}}};
    const Network net(cfg);
    const auto y = net.step(.25, .25, net.initial());
    const double la = .8*(y.v[0]*(1-.001*12)+y.p[1]/4);
    if (!(y.p[4]>y.p[0] && y.q[0]==12 && std::abs(y.p[0]-la)<1e-9 &&
          std::abs(y.v[0]-97.5)<1e-10 && std::abs(y.v[4]-127.5)<1e-10))
        throw std::runtime_error("Prescribed transfer and atrial pressure disagree");
}

void cuff_and_heart() {
    auto cfg = heart();
    cfg.nodes[2].ks = 0.001;
    cfg.cuff_protocol = eon::cuff::Protocol{0, 1, 0, 1, 30};
    Node segment{"cuff", Activation::passive, 50, 0, 1, 1};
    segment.cuff_wall = eon::cuff::Wall{0.02, 0.02, 1};
    cfg.nodes.push_back(segment);
    cfg.branches = {{"in", "LV", "cuff", 2}};
    cfg.branches[0].cuff_resistor = true;
    const Network net(cfg);
    const auto y = net.step(0.001, 0.001, net.initial());
    // The chamber solve and the accepted flow must both see the changed
    // resistance. E_L = E_R = 1 and E_sep = 4, with no pericardial pressure.
    const double q = (y.p[2] - y.p[4])*y.v[4]*y.v[4]/2;
    const double lv = 0.8*(y.v[2]*(1-0.001*q) + y.p[3]/4);
    if (!(y.v[4] > 1.01 && std::abs(q-y.q[0]) < 1e-10 && std::abs(lv-y.p[2]) < 1e-9))
        throw std::runtime_error("Cuff flow and Mynard pressure disagree");
}

void ventricular_drive() {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = true;
    cfg.nodes = {{"LV", Activation::cosine, .1, .8, 100}, {"A", Activation::pressure},
                 {"V", Activation::pressure}};
    cfg.nodes[0].rise = cfg.nodes[0].fall = .25;
    cfg.nodes[0].pactive = 20;
    cfg.nodes[1].pext = 30;
    cfg.nodes[2].pext = 5;
    // Deliberately declare the drive valve last.
    CoronaryLayer layer{"bed","A","V","","",.75,7,.03,.09,3,8,10,4,50,40,20};
    layer.drive = VentricularDrive{"LV","AV",.08};
    add_coronary_layer(cfg,layer);
    cfg.branches.push_back({"AV","LV","A",.1,0,0,0,true});
    auto alt = cfg;
    std::swap(alt.branches.front(),alt.branches.back());
    for (double l : {0.,.002}) {
        cfg.branches.back().l = alt.branches.front().l = l;
        for (bool fixed : {false,true}) {
            cfg.coronary[0].fixed_resistance = alt.coronary[0].fixed_resistance = fixed;
            Network net(cfg), other(alt);
            auto a = net.initial(), b = other.initial();
            bool eject = false;
            for (int i=1; i<=2000; ++i) {
                const double t = .0005*i;
                a = net.step(t,.0005,a);
                b = other.step(t,.0005,b);
                eject = eject || a.q[3]>0;
                const double act = t<.5 ? .5*(1.-std::cos(4*std::acos(-1.)*t)) : 0.;
                const double pim = .75*(a.p[0]-.08*a.q[3])+7*(.1+.8*act);
                const double pressure = pim+10+(a.v[3]-3)/.03;
                const double mid = fixed ? 40. : 40*(.75*std::pow(3/a.v[3],2)+.25*std::pow(8/a.v[4],2));
                if (std::abs(a.p[3]-pressure)>1.e-11 || std::abs(a.p[3]-b.p[3])>1.e-11 ||
                    std::abs(a.q[1]-(a.p[3]-a.p[4])/mid)>1.e-11)
                    throw std::runtime_error("Wrong phase, tissue pressure or layer resistance");
            }
            if (!eject) throw std::runtime_error("Drive valve never opened");
        }
    }
    // Both the cavity and the arterial attachment are solved pressures.
    // A quadratic outlet and a viscous source must read the same trial
    // pressures and flows as the tissue-pressure calculation.
    auto coupled = cfg;
    coupled.nodes[0].s = .003;
    coupled.nodes[0].slope = .00001;
    coupled.nodes[1] = {"A",Activation::passive,.1,0,300,0,0,.009};
    coupled.coronary[0].fixed_resistance = false;
    coupled.branches.back().l = 0;
    coupled.branches.back().k = .0002;
    coupled.rk4_substeps = 4;
    Network viscous(coupled);
    auto y = viscous.initial();
    bool ejected = false;
    for (int i=1; i<=500; ++i) {
        const double t = .002*i;
        y = viscous.step(t,.002,y);
        const double a = t<.5 ? .5*(1.-std::cos(4*std::acos(-1.)*t)) : 0.;
        const double e = .1+.8*a, q = y.q[3];
        const double p = 20*a+e*y.v[0]-(.003+.00001*y.p[0])*q;
        const double art = .1*y.v[1]+.009*(q-y.q[0]);
        const double bed = .75*(p-.08*q)+7*e+10+(y.v[3]-3)/.03;
        if (std::abs(y.p[0]-p)>2.e-10 || std::abs(y.p[1]-art)>2.e-10 ||
            std::abs(y.p[3]-bed)>2.e-10 || q<0 ||
            std::abs(std::max(0.,p-art)-q*(.1+.0002*q))>4.e-10)
            throw std::runtime_error("Viscous coronary drive mismatch");
        ejected = ejected || q>0;
    }
    if (!ejected) throw std::runtime_error("Quadratic outlet never opened");
    auto bad = cfg;
    bad.coronary[0].heart = "H";
    rejects("dual coronary drive",[&]{ (void)Network(bad); });
    bad = cfg;
    bad.coronary[0].drive->source_resistance = .2;
    rejects("resistance above valve total",[&]{ (void)Network(bad); });
    bad = cfg;
    bad.coronary[0].drive->outlet = "bed.in";
    rejects("wrong drive outlet",[&]{ (void)Network(bad); });
    bad = cfg;
    bad.coronary[0].drive->ventricle = "V";
    rejects("pressure as elastance",[&]{ (void)Network(bad); });
}

void coronary_ports() {
    auto cfg = heart();
    cfg.nodes.push_back({"A", Activation::pressure});
    cfg.nodes.push_back({"B", Activation::pressure});
    add_coronary_layer(cfg, {"bed", "A", "B", "heart", "LV", 0.5, 0,
                             1, 1, 2, 2, 10, 5, 4, 2, 4});
    if (Network(cfg).initial().q.at(1) != 2.5) throw std::runtime_error("Wrong bed flow");
    auto bad = cfg;
    bad.branches[1].r = 1;
    rejects("stale coronary resistance", [&] { (void)Network(bad); });
    bad.coronary[0].rm = 1;
    if (Network(bad).initial().q.at(1) != 5) throw std::runtime_error("Lost bed update");
    bad = cfg;
    bad.nodes.back().ep *= 2;
    rejects("stale coronary compliance", [&] { (void)Network(bad); });
    cfg.diaphragms.push_back({"D", "bed.a", "bed.v", 1, 1e-4, 1, 0, 0, 0});
    rejects("diaphragm on internal coronary storage", [&] { (void)Network(cfg); });
}
} // namespace

int main() try {
    direct_assembly();
    restart();
    mechanics();
    prescribed_atrium();
    cuff_and_heart();
    coronary_ports();
    ventricular_drive();
    std::cout << "Model construction, state transfer and mechanical constraints passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
