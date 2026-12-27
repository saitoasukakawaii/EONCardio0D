#include <eoncardio0d/energy.hpp>
#include <eoncardio0d/transient.hpp>

#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <unordered_map>
#include <utility>

namespace eon::cardio::diagnostic {
namespace {

constexpr double unit = 133.322e-6; // mmHg mL to J
using Link = std::pair<std::size_t, std::size_t>;

double finite(double x) {
    if (!std::isfinite(x)) throw std::overflow_error("Nonfinite energy diagnostic");
    return x;
}

void add(double& sum, double term) {
    sum = finite(sum+term);
}

bool mixed(const Node& u) {
    return u.activation == Activation::cosine_exp || u.activation == Activation::mixed_cosine;
}

// Passive wall energy is the integral of the passive transmural law from
// V0, even in a mixed chamber (activation also suppresses passive pressure).
double elastic(const Node& u, double v) {
    if (u.beta > 0) {
        const double z = u.beta*u.ep*v;
        const double f = std::abs(z) < 1.e-3 ?
            .5+z*(1./6+z*(1./12+z*(1./20+z/30))) : (z+(1-z)*std::log1p(-z))/(z*z);
        return unit*u.ep*v*v*f;
    }
    if (mixed(u)) {
        const double z = u.passive_exponent*v;
        const double f = std::abs(z) < 1.e-3 ?
            .5+z*(1./6+z*(1./24+z*(1./120+z/720))) : (std::expm1(z)-z)/(z*z);
        return unit*u.ep*v*v*f + unit*u.passive_offset*v;
    }
    return .5*unit*u.ep*v*v;
}

struct Ledger {
    const Config& cfg;
    detail::Stepper work;
    EnergyBalance total;
    std::vector<Link> edges, pairs;
    std::vector<std::optional<double>> layer_ptm;
    std::size_t offset = 0;
    std::vector<double> mean_rate;
    long double expected = 0;

    explicit Ledger(const Config& config) : cfg(config) {
        if (cfg.cuff_protocol || !cfg.hearts.empty())
            throw std::invalid_argument("Energy unavailable for cuff or Mynard models");
        std::unordered_map<std::string, std::size_t> index;
        for (std::size_t i = 0; i < cfg.nodes.size(); ++i) {
            const auto& u = cfg.nodes[i];
            if (u.activation == Activation::pressure_law || u.activation == Activation::mynard)
                throw std::invalid_argument("Missing passive energy law at " + u.name);
            index.emplace(u.name, i);
        }
        if (!cfg.coronary.empty()) {
            layer_ptm.resize(cfg.nodes.size());
            for (const auto& d : cfg.coronary) {
                layer_ptm[index.at(d.name+".a")] = d.ptm1;
                layer_ptm[index.at(d.name+".v")] = d.ptm2;
            }
        }
        for (const auto& e : cfg.branches) {
            if (e.dynamic_valve)
                throw std::invalid_argument("Moving-area valve energy unavailable at " + e.name);
            edges.emplace_back(index.at(e.from), index.at(e.to));
            if (e.kp > 0) offset += 2;
        }
        for (const auto& d : cfg.diaphragms)
            pairs.emplace_back(index.at(d.atrium), index.at(d.ventricle));
        total.nodes.resize(cfg.nodes.size());
        total.branches.resize(edges.size());
        total.diaphragms.resize(pairs.size());
        work.rk_sample = [&](const State& y, const State& rate, double h) {
            sample(y, &rate, nullptr, h);
        };
        work.accepted = [&](const State& old, const State& y, double h) {
            if (total.substeps == 0) total.initial_j = storage(old, &StoredEnergy::initial_j);
            if (!cfg.rk4) backward(old, y, h);
            total.final_j = storage(y, &StoredEnergy::final_j);
            const double delta = total.final_j-total.initial_j;
            const double error = finite(delta-static_cast<double>(expected));
            total.max_cumulative_error_j = std::max(total.max_cumulative_error_j, std::abs(error));
            ++total.substeps;
        };
    }

    bool layer(std::size_t i) const {
        return !layer_ptm.empty() && layer_ptm[i].has_value();
    }

    double transmural(std::size_t i, double volume) const {
        const auto& u = cfg.nodes[i];
        return *layer_ptm[i]+(volume-u.vinit)*u.ep;
    }

    double storage(const State& y, double StoredEnergy::*field) {
        double sum = 0;
        for (std::size_t i = 0; i < total.nodes.size(); ++i) {
            const auto& u = cfg.nodes[i];
            if (layer(i)) {
                // CoronaryLayer uses Vinit at Ptm, not V0 at zero pressure.
                const double ptm = transmural(i,y.v[i]);
                total.nodes[i].*field = .5*unit*ptm*ptm/u.ep;
            } else {
                total.nodes[i].*field = elastic(u, y.v[i]-u.v0);
            }
            sum += total.nodes[i].*field;
        }
        for (std::size_t j = 0; j < edges.size(); ++j) {
            total.branches[j].*field = .5*unit*cfg.branches[j].l*y.q[j]*y.q[j];
            sum += total.branches[j].*field;
        }
        for (std::size_t j = 0; j < pairs.size(); ++j) {
            const auto& d = cfg.diaphragms[j];
            const double x = y.motion[offset+2*j], speed = y.motion[offset+2*j+1];
            total.diaphragms[j].*field = .5*(d.ke*x*x+d.mass*speed*speed);
            sum += total.diaphragms[j].*field;
        }
        return finite(sum);
    }

    void backward(const State& old, const State& y, double h) {
        // work.out holds the endpoint algebraic outflow, including injections.
        // Transfers and absolute injections shift V* by mean-minus-endpoint transport.
        mean_rate.resize(work.out.size());
        for (std::size_t i = 0; i < mean_rate.size(); ++i) mean_rate[i] = -work.out[i];
        if (!work.mean_supply.empty())
            for (std::size_t i = 0; i < mean_rate.size(); ++i)
                mean_rate[i] += work.mean_supply[i]-work.supply[i];
        double damping = 0;
        for (std::size_t j = 0; j < edges.size(); ++j) {
            const auto& e = cfg.branches[j];
            if (e.prescribed_flow) {
                const auto [a, b] = edges[j];
                mean_rate[a] -= y.qmean[j]-y.q[j];
                mean_rate[b] += y.qmean[j]-y.q[j];
            }
            if (e.l > 0) {
                const double dq = y.q[j]-old.q[j];
                damping += .5*unit*e.l*dq*dq;
            }
        }
        for (std::size_t i = 0; i < cfg.nodes.size(); ++i) {
            const double dv = y.v[i]-old.v[i];
            damping += .5*unit*cfg.nodes[i].ep*dv*dv;
        }
        add(total.be_damping_j, damping);
        expected -= damping;
        sample(y, nullptr, &old, h);
    }

    // Regazzoni et al., JCP 457 (2022), Definitions 1-4, Eq. (13).
    // Evaluate the passive energy rate and the power budget independently.
    void sample(const State& y, const State* rate, const State* old, double h) {
        double budget = 0, derivative = 0;
        auto input = [&](double& sum, double power) {
            add(sum, h*power);
            budget += power;
        };
        auto loss = [&](double& sum, double power) {
            add(sum, h*power);
            budget -= power;
        };
        for (std::size_t i = 0; i < cfg.nodes.size(); ++i) {
            const auto& u = cfg.nodes[i];
            auto& item = total.nodes[i];
            const double supply = !work.mean_supply.empty() ? work.mean_supply[i] :
                (work.supply.empty() ? u.qsource : work.supply[i]);
            input(item.port_j, unit*y.p[i]*supply);
            if (u.ep == 0) continue;
            const double v = y.v[i]-u.v0;
            double ext = work.exterior.empty() ? u.pext : work.exterior[i];
            const double dv = rate ? rate->v[i] : mean_rate[i];
            const double instant = rate ? dv : -work.out[i];
            const double damping = (u.s+u.slope*y.p[i])*instant;
            double passive = u.ep*v;
            double active = (work.elastance[i]-u.ep)*v;
            if (layer(i)) {
                passive = transmural(i,y.v[i]);
                // B4 is a one-way imposed tissue pressure. Its work is
                // external to the vascular storage, with no LV reaction term.
                ext = y.p[i]-passive;
                active = 0;
            } else if (u.beta > 0) {
                passive = -std::log1p(-u.beta*u.ep*v)/u.beta;
                active = 0;
            } else if (mixed(u)) {
                passive = u.passive_amplitude*std::expm1(u.passive_exponent*v)+u.passive_offset;
                active = y.p[i]-ext-passive;
            } else if (u.pactive > 0) {
                active += u.pactive*((work.elastance[i]-u.ep)/u.ea);
            }
            derivative += unit*passive*dv;
            input(item.active_j, -unit*active*dv);
            input(item.external_j, -unit*ext*dv);
            loss(item.viscous_loss_j, unit*damping*instant);
            if (!rate) input(total.be_transfer_correction_j, unit*damping*(instant-dv));
        }

        for (std::size_t j = 0; j < edges.size(); ++j) {
            const auto& e = cfg.branches[j];
            const auto [a, b] = edges[j];
            auto& item = total.branches[j];
            const double q = !rate && e.prescribed_flow ? y.qmean[j] : y.q[j];
            const double head = y.p[a]-y.p[b];
            if (cfg.nodes[a].activation == Activation::pressure)
                input(total.nodes[a].port_j, unit*y.p[a]*q);
            if (cfg.nodes[b].activation == Activation::pressure)
                input(total.nodes[b].port_j, -unit*y.p[b]*q);
            if (e.prescribed_flow) {
                input(item.transfer_j, -unit*head*q);
            } else if (e.cq > 0 || e.bed || layer(a) || layer(b)) {
                // Includes the actual stage resistance of coronary legs.
                loss(item.hydraulic_loss_j, unit*head*q);
            } else {
                loss(item.hydraulic_loss_j, unit*(e.r+e.k*std::abs(q))*q*q);
                if (e.l > 0) {
                    const double dq = rate ? rate->q[j] : (q-old->q[j])/h;
                    derivative += unit*e.l*q*dq;
                }
            }
        }

        for (std::size_t j = 0; j < pairs.size(); ++j) {
            const auto& d = cfg.diaphragms[j];
            const auto [a, b] = pairs[j];
            auto& item = total.diaphragms[j];
            const auto k = offset+2*j;
            const double x = y.motion[k], speed = y.motion[k+1];
            const double accel = rate->motion[k+1]; // diaphragms require RK4
            const double tissue = d.ksta*work.elastance[a]-d.kstv*work.elastance[b];
            // Infer the mechanical pressure force from the integrated equation,
            // independently of the pressure-work sign in the fluid equations.
            const double pressure = d.mass*accel+d.ke*x+d.kf*speed-tissue;
            derivative += d.ke*x*rate->motion[k]+d.mass*speed*accel;
            input(item.tissue_j, tissue*speed);
            loss(item.damping_loss_j, d.kf*speed*speed);
            input(item.pressure_force_j, pressure*speed);
            input(item.fluid_sweep_j, unit*(y.p[b]-y.p[a])*1.e6*d.area*speed);
        }
        add(total.integrated_storage_rate_j, h*derivative);
        total.max_stage_error_w = std::max(total.max_stage_error_w,
                                           std::abs(finite(derivative-budget)));
        expected += h*budget;
        ++total.evaluations;
    }

    EnergyBalance finish(double duration) {
        total.duration_s = finite(duration);
        for (const auto& u : total.nodes) {
            add(total.active_j, u.active_j);
            add(total.external_j, u.external_j);
            add(total.port_j, u.port_j);
            add(total.viscous_loss_j, u.viscous_loss_j);
        }
        for (const auto& e : total.branches) {
            add(total.transfer_j, e.transfer_j);
            add(total.hydraulic_loss_j, e.hydraulic_loss_j);
        }
        for (const auto& d : total.diaphragms) {
            add(total.interface_j, d.pressure_force_j+d.fluid_sweep_j);
            add(total.tissue_j, d.tissue_j);
            add(total.damping_loss_j, d.damping_loss_j);
        }
        total.stored_change_j = finite(total.final_j-total.initial_j);
        total.input_j = finite(total.active_j+total.port_j+total.external_j+
                               total.transfer_j+total.tissue_j);
        total.loss_j = finite(total.viscous_loss_j+total.hydraulic_loss_j+total.damping_loss_j);
        total.balance_error_j = finite(total.stored_change_j-(total.input_j-total.loss_j));
        total.accounted_error_j = finite(total.balance_error_j-total.interface_j+
                                         total.be_damping_j-total.be_transfer_correction_j);
        return std::move(total);
    }
};

void verify(const State& actual, const State& saved) {
    for (auto field : {&State::p, &State::v, &State::q, &State::motion, &State::ppc,
                       &State::qmean, &State::qforward})
        if (actual.*field != saved.*field)
            throw std::invalid_argument("Energy replay disagrees with saved states");
}

} // namespace

EnergyBalance energy_balance(const Config& cfg, const Result& result) {
    for (const auto& wave : cfg.boundaries)
        if (wave.clock == BoundaryClock::absolute)
            throw std::invalid_argument("Cannot replay absolute boundaries as a single beat");
    if (cfg.time_course || cfg.steps_per_cycle < 2 ||
        result.beat.size() != static_cast<std::size_t>(cfg.steps_per_cycle) ||
        result.dt != (60./cfg.hr)/cfg.steps_per_cycle)
        throw std::invalid_argument("Incompatible final beat for energy replay");
    const Network net(cfg);
    Ledger ledger(net.config());
    const State* old = &result.beat_start;
    for (std::size_t i = 0; i < result.beat.size(); ++i) {
        ledger.work.step(net, static_cast<double>(i+1)*result.dt, result.dt, *old);
        verify(ledger.work.next, result.beat[i]);
        old = &result.beat[i];
    }
    return ledger.finish(60./cfg.hr);
}

EnergyBalance energy_balance(const Config& cfg, const TimeCourseSummary& result) {
    if (!cfg.time_course) throw std::invalid_argument("Missing time course for energy replay");
    const auto& plan = *cfg.time_course;
    plan.validate();
    if (result.integration.sample_count != static_cast<std::size_t>(plan.total_steps) ||
        result.integration.last.time_s != plan.duration_s)
        throw std::invalid_argument("Incompatible time course for energy replay");
    const Network net(cfg);
    Ledger ledger(net.config());
    State old = net.initial();
    verify(old, result.integration.initial);
    double start = 0;
    for (int i = 0; i < plan.total_steps; ++i) {
        const double end = i+1 == plan.total_steps ? plan.duration_s :
            plan.duration_s*(static_cast<double>(i+1)/plan.total_steps);
        ledger.work.step(net, end, end-start, old);
        std::swap(old, ledger.work.next);
        start = end;
    }
    verify(old, result.integration.last.state);
    return ledger.finish(plan.duration_s);
}

} // namespace eon::cardio::diagnostic
