#include <eoncardio0d/energy.hpp>
#include <eoncardio0d/stenosis.hpp>
#include <eoncardio0d/transient.hpp>

#include <cmath>
#include <iostream>
#include <stdexcept>

namespace {
using namespace eon::cardio;
using diagnostic::energy_balance;
constexpr double unit = 133.322e-6;

void near(double a, double b, double tol = 1.e-12) {
    if (!(std::abs(a-b) <= tol)) {
        std::cerr << "got " << a << ", wanted " << b << " +/- " << tol << '\n';
        throw std::runtime_error("Energy mismatch");
    }
}

template<class F> void rejected(F f) {
    try { f(); } catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("Accepted invalid energy replay");
}

Config circuit(bool rk4) {
    Config cfg;
    cfg.hr = 60;
    cfg.rk4 = rk4;
    cfg.max_cycles = 2;
    cfg.steps_per_cycle = 128;
    cfg.nodes = {{"A", Activation::passive, 1, 0, 22, 2}, {"B", Activation::pressure}};
    cfg.branches = {{"load", "A", "B", 1}};
    return cfg;
}

void decay(bool rk4) {
    auto cfg = circuit(rk4);
    auto r = simulate(cfg);
    const auto e = energy_balance(cfg, r);
    near(e.duration_s, 1.);
    near(e.substeps, 128);
    near(e.evaluations, rk4 ? 512 : 128);
    const double gain = rk4 ? std::exp(-1.) : std::pow(1.+1./128, -128);
    near(e.initial_j, .5*unit*400*gain*gain, 2.e-12);
    near(e.final_j, e.initial_j*gain*gain);
    near(e.balance_error_j, -e.be_damping_j, 3.e-12);
    near(e.be_damping_j, rk4 ? 0 : e.hydraulic_loss_j/256);
    near(e.hydraulic_loss_j, e.branches[0].hydraulic_loss_j);
    near(e.loss_j, e.hydraulic_loss_j);
    near(e.integrated_storage_rate_j, -e.loss_j);
    near(e.max_stage_error_w, 0);
    near(e.max_cumulative_error_j, 0, 3.e-12);
    near(e.input_j, 0);
    r.beat.front().v.front() += .1;
    rejected([&]{ energy_balance(cfg, r); });
    r.beat_start.q.clear();
    rejected([&]{ energy_balance(cfg, r); });
}

diagnostic::EnergyBalance course(Config cfg, int steps, int stride) {
    cfg.time_course = TimeCourse{1., steps, stride, 1};
    auto r = stream_time_course(cfg, [](const auto&) {});
    auto e = energy_balance(cfg, r);
    near(e.duration_s, 1.);
    near(e.max_stage_error_w, 0, 1.e-10);
    r.integration.last.state.q[0] += .1;
    rejected([&]{ energy_balance(cfg, r); });
    return e;
}

void pressure_step(bool rk4) {
    auto cfg = circuit(rk4);
    cfg.nodes[0] = {"A", Activation::pressure};
    cfg.nodes[0].pext = 9;
    cfg.nodes[1].pext = 3;
    cfg.branches[0].l = .5;
    cfg.branches[0].r = 2;
    const auto e = course(cfg, 512, 64);
    // .5 q' + 2 q = 6, q(0)=0. Pressure-to-pressure bypass has
    // zero inventory transfer but positive net power from the reservoirs.
    const double gain = rk4 ? std::exp(-4.) : std::pow(1+4./512, -512);
    const double volume = 3*(1-(1-gain)/4);
    near(e.initial_j, 0);
    near(e.final_j, unit*.25*9*(1-gain)*(1-gain));
    near(e.nodes[0].port_j, unit*9*volume);
    near(e.nodes[1].port_j, -unit*3*volume);
    near(e.port_j, e.input_j);
    near(e.port_j, unit*6*volume);
    near(e.loss_j, e.port_j-e.final_j-e.be_damping_j);
    near(e.accounted_error_j, 0);
}

void bolus(bool rk4) {
    auto cfg = circuit(rk4);
    const auto saved = simulate(cfg);
    cfg.nodes[0].s = .5;
    cfg.branches[0].prescribed_flow = true;
    cfg.branches[0].r = 0;
    cfg.boundaries = {{"load", BoundaryKind::transfer, {{0,0},{1,0}}},
                      {"A", BoundaryKind::injection, {{.125,0},{.25,8},{.375,0}},
                       BoundaryClock::absolute}};
    rejected([&]{ energy_balance(cfg, saved); });
    const auto e = course(cfg, 1, 1);
    near(e.substeps, 4);
    near(e.stored_change_j, 20.5*unit);
    near(e.port_j, unit*(rk4 ? 20.5+8./3 : 22.75));
    near(e.viscous_loss_j, unit*(rk4 ? 8./3 : 4.));
    near(e.be_damping_j, unit*(rk4 ? 0 : .25));
    near(e.be_transfer_correction_j, unit*(rk4 ? 0 : 2.));
    near(e.accounted_error_j, 0);
}

void pulse(bool rk4) {
    auto cfg = circuit(rk4);
    cfg.nodes[0].s = .5;
    cfg.nodes[1].pext = 5;
    cfg.branches[0].prescribed_flow = true;
    cfg.branches[0].r = 0;
    cfg.boundaries = {{"load", BoundaryKind::transfer, {{0,0},{.125,8},{.25,0},{1,0}}}};
    const auto e = course(cfg, 1, 1);
    // Two half-mL transfers, completely invisible at the output endpoint.
    near(e.substeps, 3);
    near(e.evaluations, rk4 ? 12 : 3);
    near(e.stored_change_j, -19.5*unit);
    near(e.port_j, -5*unit);
    near(e.viscous_loss_j, unit*(rk4 ? 8./3 : 4.));
    near(e.transfer_j, unit*(rk4 ? -14.5+8./3 : -12.25));
    near(e.be_damping_j, unit*(rk4 ? 0 : .25));
    near(e.be_transfer_correction_j, unit*(rk4 ? 0 : 2.));
    near(e.accounted_error_j, 0);
    if (rk4) {
        // The knot at 1/4 coincides with a regular cut and the one at
        // 1/8 does not. Count the union and integrate the same pulse.
        cfg.rk4_substeps = 4;
        const auto split = course(cfg, 1, 1);
        near(split.substeps, 5);
        near(split.evaluations, 20);
        near(split.viscous_loss_j, e.viscous_loss_j);
        near(split.transfer_j, e.transfer_j);
        near(split.port_j, e.port_j);
        near(split.stored_change_j, e.stored_change_j);
    }
}

void activation() {
    auto cfg = circuit(true);
    auto& a = cfg.nodes[0];
    a.activation = Activation::cosine;
    a.ea = 2;
    a.pext = -2;
    a.pactive = 3;
    a.rise = a.fall = .25;
    a.vinit = 12;
    cfg.branches[0].prescribed_flow = true;
    cfg.branches[0].r = 0;
    cfg.boundaries = {{"load", BoundaryKind::transfer, {{0,-1},{1,-1}}}};
    const auto e = course(cfg, 32, 11);
    // Integral of the symmetric activation is 1/4, centroid 1/4 s.
    near(e.active_j, -unit*.25*(2*10.25+3));
    near(e.external_j, 2*unit);
    near(e.stored_change_j, 10.5*unit);
    near(e.transfer_j, unit*(10.5-2+.25*(2*10.25+3)));
    near(e.balance_error_j, 0);
}

void boundary_ports(bool rk4) {
    auto cfg = circuit(rk4);
    cfg.nodes[1] = {"B", Activation::junction};
    cfg.nodes[1].qsource = 3;
    cfg.branches[0].k = .5;
    cfg.boundaries = {{"A", BoundaryKind::injection, {{0,-1},{1,-1}}},
                      {"A", BoundaryKind::reference, {{0,5},{1,5}}}};
    const auto e = course(cfg, 100, 33);
    const double mean_pressure = 21+5+(rk4 ? 0 : .01);
    near(e.nodes[0].port_j, -unit*mean_pressure);
    near(e.nodes[1].port_j, unit*(mean_pressure+7.5)*3);
    near(e.stored_change_j, unit*42);
    near(e.hydraulic_loss_j, unit*7.5*3);
    near(e.external_j, -unit*10);
    near(e.accounted_error_j, 0);
}

void nonlinear() {
    auto cfg = circuit(true);
    auto& a = cfg.nodes[0];
    a.beta = .025;
    const auto e = course(cfg, 600, 11);
    cfg.rk4_substeps = 12;
    const auto decimated = course(cfg, 50, 9);
    near(decimated.substeps, 600);
    near(decimated.evaluations, 2400);
    near(decimated.final_j, e.final_j);
    near(decimated.loss_j, e.loss_j);
    cfg.rk4_substeps = 1;
    near(e.initial_j, unit*(.5+.5*std::log(.5))/(a.beta*a.beta));
    near(e.active_j, 0);
    near(e.balance_error_j, 0, 5.e-12);
    a.beta = 0;
    a.activation = Activation::mixed_cosine;
    a.passive_exponent = .05;
    a.passive_amplitude = 20;
    a.ea = 3;
    a.rise = a.fall = .25;
    const auto m = course(cfg, 600, 7);
    near(m.initial_j, unit*400*(std::expm1(1.)-1.));
    near(m.balance_error_j, 0, 5.e-12);
    if (!(m.active_j > 0)) throw std::runtime_error("Missing mixed wall work");
    a.passive_offset = 2.564;
    const auto shifted = course(cfg, 600, 7);
    near(shifted.initial_j, m.initial_j+unit*a.passive_offset*20);
    near(shifted.balance_error_j, 0, 5.e-12);
    a = {"A", Activation::pressure_law, 0, 0, 12};
    a.pressure_law = [](double, double v){ return WallResponse{v, 1}; };
    const auto r = simulate(cfg);
    rejected([&]{ energy_balance(cfg, r); });
}

void coronary() {
    Config cfg;
    cfg.rk4 = true;
    cfg.hr = 60;
    cfg.nodes = {{"LV", Activation::cosine,.1,.5,100},
                 {"A", Activation::pressure},{"B", Activation::pressure}};
    cfg.nodes[0].rise = cfg.nodes[0].fall = .25;
    cfg.nodes[1].pext = 85;
    cfg.nodes[2].pext = 5;
    CoronaryLayer d{"leg","A","B","","",.5,7,.01,.03,1.,3.,40.,5.,35.,50.,15.};
    d.drive = VentricularDrive{"LV","",0.};
    add_coronary_layer(cfg,d);
    for (bool fixed : {false,true}) {
        cfg.coronary[0].fixed_resistance = fixed;
        const auto e = course(cfg, 2000, 97);
        near(e.nodes[3].initial_j, .5*unit*.01*40*40);
        near(e.nodes[4].initial_j, .5*unit*.03*5*5);
        near(e.external_j,e.nodes[3].external_j+e.nodes[4].external_j);
        near(e.balance_error_j,0,1.e-11);
        if (!(e.hydraulic_loss_j>0 && std::abs(e.external_j)>1.e-5))
            throw std::runtime_error("Missing coronary work");
    }
}

void stenosis(bool rk4) {
    auto cfg = circuit(rk4);
    const auto s = stenosis_parameters({.006,.004,.5,1060,.0035});
    const double q = -2.;
    cfg.nodes[0] = {"A",Activation::pressure};
    cfg.nodes[1].pext = -(s.resistance+s.quadratic_loss*std::abs(q))*q;
    cfg.branches[0] = {"narrow","A","B",s.resistance,s.inertance,s.quadratic_loss,q};
    const auto e = course(cfg, 1024, 77);
    near(e.initial_j,.5*unit*s.inertance*q*q);
    near(e.final_j,e.initial_j);
    near(e.hydraulic_loss_j,-unit*cfg.nodes[1].pext*q);
    near(e.port_j,e.hydraulic_loss_j);
    near(e.balance_error_j,0);
}

void mechanical() {
    auto cfg = circuit(true);
    cfg.nodes[1] = {"B", Activation::passive, 1, 0, 40};
    cfg.diaphragms = {{"wall", "A", "B", .2, .0001, 120., 1., .04, .02}};
    const auto e = course(cfg, 4000, 800);
    const auto& d = e.diaphragms.at(0);
    near(d.pressure_force_j, d.fluid_sweep_j);
    near(e.interface_j, 2*d.pressure_force_j);
    near(e.balance_error_j, e.interface_j, 1.e-10);
    if (!(std::abs(e.interface_j) > 1.e-6 && d.damping_loss_j > 0))
        throw std::runtime_error("Missing moving-interface terms");
}

} // namespace

int main() {
    try {
        for (bool rk4 : {false, true}) {
            decay(rk4);
            pressure_step(rk4);
            bolus(rk4);
            pulse(rk4);
            boundary_ports(rk4);
            stenosis(rk4);
        }
        activation();
        nonlinear();
        coronary();
        mechanical();
        std::cout << "Energy balance tests passed\n";
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
