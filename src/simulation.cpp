#include <eoncardio0d/transient.hpp>
#include <eoncardio0d/sampled_signal.hpp>

#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace eon::cardio {
namespace {

double volume(const State& y) {
    const double total = std::accumulate(y.v.begin(), y.v.end(), 0.0);
    if (!std::isfinite(total)) throw std::runtime_error("Nonfinite blood volume");
    return total;
}

// Compare phase-matched waveforms. Each channel has its own scale.
struct BeatError {
    std::vector<double> diff, scale;

    bool l2;
    BeatError(std::size_t count, bool relative_l2)
        : diff(count), scale(count, relative_l2 ? 0.0 : 1.0), l2(relative_l2) {}

    void update(const State& y, const State& old) {
        std::size_t i = 0;
        for (auto member : {&State::p, &State::v, &State::q, &State::motion}) {
            const auto& a = y.*member;
            const auto& b = old.*member;
            for (std::size_t j = 0; j < a.size(); ++j, ++i) {
                if (l2) {
                    diff[i] = std::hypot(diff[i], a[j] - b[j]);
                    scale[i] = std::hypot(scale[i], a[j]);
                } else {
                    diff[i] = std::max(diff[i], std::abs(a[j] - b[j]));
                    scale[i] = std::max(scale[i], std::abs(a[j]));
                }
            }
        }
    }

    double maximum(std::size_t& worst) const {
        double error = 0;
        for (std::size_t i = 0; i < diff.size(); ++i) {
            const double ratio = diff[i] / std::max(scale[i], 1e-12);
            if (!std::isfinite(ratio)) throw std::runtime_error("Nonfinite cycle error");
            if (ratio > error) {
                worst = i;
                error = ratio;
            }
        }
        return error;
    }
};

} // namespace

namespace detail {

// The protocol owns its network copy. Only two scalar boundary values can
// change. Topology, state layout and Hill normalizations stay valid throughout.
class Boundaries {
public:
    explicit Boundaries(Config cfg) : net_(std::move(cfg)) {
        const auto& nodes = net_.config().nodes;
        for (std::size_t i = 0; i < nodes.size(); ++i) {
            const auto& node = nodes[i];
            if (node.activation == Activation::pressure || node.activation == Activation::junction)
                ports_.emplace(node.name, i);
            supplied_ += node.qsource;
        }
        // A waveform owns its port for the full protocol. A segment cannot
        // silently override its scalar fallback.
        for (const auto& wave : net_.config().boundaries)
            if (wave.kind != BoundaryKind::transfer) ports_.erase(wave.name);
        // Orient each crossing into storage. Reservoir-to-reservoir and
        // internal links transfer no blood across the system boundary.
        for (std::size_t j = 0; j < net_.links_.size(); ++j) {
            const auto [a, b] = net_.links_[j];
            const bool from = nodes[a].activation == Activation::pressure;
            const bool to = nodes[b].activation == Activation::pressure;
            if (from != to) crossings_.emplace_back(j, from ? 1.0 : -1.0);
        }
    }

    const Network& network() const { return net_; }

    // The requested integral is evaluated from the waveform alone. The
    // applied integral uses actual stage fluxes or accepted BE substeps.
    // This distinguishes a junction's endpoint rule from an injection's
    // exact linear integral, even when several sources share one network.
    void track_inputs(double duration, Stepper& work, std::vector<PrescribedVolume>& result) const {
        const auto& waves = net_.config().boundaries;
        for (std::size_t k = 0; k < waves.size(); ++k) {
            const auto& wave = waves[k];
            if (wave.clock != BoundaryClock::absolute || wave.kind == BoundaryKind::pressure ||
                wave.kind == BoundaryKind::reference) continue;
            diagnostic::SampledSignal signal;
            signal.append(0, wave.samples.front().value);
            for (const auto& p : wave.samples)
                if (p.time_s > 0 && p.time_s < duration) signal.append(p.time_s,p.value);
            signal.append(duration,interpolate(wave,duration));
            const auto s = signal.summary();
            result.push_back({k,s.positive_integral,s.negative_integral,s.integral,0});
        }
        if (result.empty()) return;
        const bool rk = net_.config().rk4;
        auto& observe = rk ? work.rk_sample : work.accepted;
        observe = [this,&result,&work,rk,carry=Vector(result.size())](
            const State& first, const State& second, double h) mutable {
            const auto& flows = rk ? first.q : second.qmean;
            const auto& supply = work.mean_supply.empty() ? work.supply : work.mean_supply;
            for (std::size_t i = 0; i < result.size(); ++i) {
                auto& entry = result[i];
                const auto k = entry.boundary, target = net_.boundary_targets_[k];
                const double rate = net_.cfg_.boundaries[k].kind == BoundaryKind::transfer ?
                    flows[target] : supply[target];
                const double term = h*rate-carry[i];
                const double next = entry.applied_ml+term;
                carry[i] = (next-entry.applied_ml)-term;
                if (!std::isfinite(next)) throw std::overflow_error("Prescribed volume overflow");
                entry.applied_ml = next;
            }
        };
    }

    void validate(const std::vector<BoundaryOverride>& overrides) const {
        if (overrides.empty()) return;
        std::unordered_set<std::size_t> changed;
        for (const auto& entry : overrides) {
            const auto port = ports_.find(entry.node);
            if (port == ports_.end() || !std::isfinite(entry.value) ||
                !changed.insert(port->second).second)
                throw std::invalid_argument("Invalid or duplicate boundary override: " + entry.node);
        }
    }

    void apply(const std::vector<BoundaryOverride>& overrides) {
        if (overrides.empty()) return;
        for (const auto& entry : overrides) {
            auto& node = net_.cfg_.nodes[ports_.at(entry.node)];
            if (node.activation == Activation::pressure) node.pext = entry.value;
            else node.qsource = entry.value;
        }
        supplied_ = 0;
        for (const auto& node : net_.config().nodes) supplied_ += node.qsource;
    }

    // Preserve the two historical summation orders. Fixed-step runs add
    // each crossing's volume directly. Transients sum rates before scaling.
    double accumulate(const State& y, const Stepper& work, double weight = 1, double total = 0) const {
        const auto& flows = y.qmean.empty() ? y.q : y.qmean;
        total += weight * (net_.cfg_.boundaries.empty() ? supplied_ : work.source_mean);
        for (const auto& [j, sign] : crossings_) total += weight * sign * flows[j];
        if (!std::isfinite(total)) throw std::runtime_error("Nonfinite boundary exchange");
        return total;
    }

private:
    Network net_;
    std::unordered_map<std::string, std::size_t> ports_;
    std::vector<std::pair<std::size_t, double>> crossings_;
    double supplied_ = 0;
};

} // namespace detail

Result simulate(const Config& cfg) {
    for (const auto& wave : cfg.boundaries)
        if (wave.clock == BoundaryClock::absolute)
            throw std::invalid_argument("Absolute boundary requires a transient or fixed duration: " + wave.name);
    if (cfg.time_course)
        throw std::invalid_argument("Fixed duration requires stream_time_course");
    if (cfg.cuff_protocol)
        throw std::invalid_argument("Cuff requires absolute time. Use simulate_transient or Network::step.");
    if (cfg.steps_per_cycle < 2 || cfg.min_cycles < 2 || cfg.max_cycles < cfg.min_cycles || !(cfg.tol > 0 && cfg.tol < 1))
        throw std::invalid_argument("Require at least two steps, 2 <= min_cycles <= max_cycles and 0 < tol < 1");

    if (cfg.stable_cycles < 1 || cfg.stable_cycles >= cfg.max_cycles)
        throw std::invalid_argument("Require 1 <= stable_cycles < max_cycles");
    const detail::Boundaries boundaries(cfg);
    const Network& net = boundaries.network();
    detail::Stepper stepper;
    const State initial = net.initial();
    Result result;
    result.dt = (60.0 / cfg.hr) / cfg.steps_per_cycle;
    result.volume_initial = volume(initial);
    result.beat.resize(static_cast<std::size_t>(cfg.steps_per_cycle));

    // Compare each phase before swapping out its sample. After the first
    // beat the displaced vectors become output buffers for the next step.
    auto& next = stepper.next;
    for (int cycle = 0; cycle < cfg.max_cycles; ++cycle) {
        BeatError error(2 * cfg.nodes.size() + cfg.branches.size() + initial.motion.size(), cfg.relative_l2);
        const State* previous = cycle == 0 ? &initial : &result.beat.back();
        for (std::size_t i = 0; i < result.beat.size(); ++i) {
            stepper.step(net, static_cast<double>(i + 1) * result.dt, result.dt, *previous);
            if (cycle != 0) error.update(next, result.beat[i]);
            result.boundary_net_ml = boundaries.accumulate(next, stepper, result.dt, result.boundary_net_ml);
            const double drift = std::abs(volume(next) - result.volume_initial - result.boundary_net_ml);
            if (!std::isfinite(drift)) throw std::runtime_error("Nonfinite volume drift");
            result.volume_max_drift = std::max(result.volume_max_drift, drift);
            std::swap(result.beat[i], next);
            previous = &result.beat[i];
        }
        result.cycles = cycle + 1;
        if (cycle == 0) continue;
        result.beat_error = error.maximum(result.worst_channel);
        // min_cycles limits when to stop, not when to start comparing.
        result.stable_cycles = result.beat_error < cfg.tol ? result.stable_cycles + 1 : 0;
        if (result.cycles >= cfg.min_cycles && result.stable_cycles >= cfg.stable_cycles) {
            result.converged = true;
            break;
        }
    }
    // At least two beats were computed. The last swap displaced the previous
    // beat's endpoint, which is the initial state of the reported beat.
    result.beat_start = std::move(next);
    return result;
}

namespace {

// Keep a single integration path for stored and streaming histories. The
// destination of each accepted step determines which buffers can be reused.
TransientSummary integrate(Config cfg, const std::vector<TransientSegment>& segments,
                           std::vector<TransientSample>* history, const TransientObserver& observe) {
    if (segments.empty()) throw std::invalid_argument("Empty transient protocol");
    if (cfg.time_course)
        throw std::invalid_argument("Choose either a fixed time course or explicit transient segments");
    detail::Boundaries boundaries(std::move(cfg));
    const auto capacity = history ? history->max_size() : std::numeric_limits<std::size_t>::max();
    std::size_t count = 0;
    double duration = 0;
    for (const auto& seg : segments) {
        if (!(std::isfinite(seg.duration_s) && seg.duration_s > 0 && seg.steps > 0) ||
            seg.steps > capacity - count)
            throw std::invalid_argument("Invalid transient duration or step count");
        const double end = duration + seg.duration_s;
        if (!std::isfinite(end) || end <= duration ||
            duration + seg.duration_s / static_cast<double>(seg.steps) <= duration)
            throw std::invalid_argument("Unrepresentable transient time");
        boundaries.validate(seg.boundary);
        duration = end;
        count += seg.steps;
    }
    TransientSummary result;
    boundaries.apply(segments.front().boundary);
    const Network& net = boundaries.network();
    result.initial = net.initial();
    result.volume_initial_ml = volume(result.initial);
    if (history) history->reserve(count); // pointers to previous states remain stable
    const State* previous = &result.initial;
    detail::Stepper stepper;
    boundaries.track_inputs(duration, stepper, result.prescribed);
    double time = 0, external = 0;
    for (const auto& seg : segments) {
        if (result.sample_count) boundaries.apply(seg.boundary);
        const double start = time;
        const double end = start + seg.duration_s;
        for (std::size_t i = 0; i < seg.steps; ++i) {
            const double next = (i == seg.steps - 1) ? end :
                start + seg.duration_s * (static_cast<double>(i + 1) / static_cast<double>(seg.steps));
            const double h = next - time;
            if (!(h > 0)) throw std::invalid_argument("Unrepresentable transient step");
            stepper.step(net, next, h, *previous);
            auto& state = stepper.next;
            external += h * boundaries.accumulate(state, stepper);
            const double residual = volume(state) - result.volume_initial_ml - external;
            if (!std::isfinite(residual)) throw std::runtime_error("Nonfinite transient inventory");
            result.volume_max_residual_ml = std::max(result.volume_max_residual_ml, std::abs(residual));
            auto& sample = history ? history->emplace_back() : result.last;
            std::swap(sample.state, state);
            sample.time_s = next;
            sample.external_net_ml = external;
            sample.volume_residual_ml = residual;
            ++result.sample_count;
            if (observe) observe(sample);
            previous = &sample.state;
            time = next;
        }
    }
    return result;
}

} // namespace

TransientResult simulate_transient(Config cfg, const std::vector<TransientSegment>& segments) {
    TransientResult result;
    auto summary = integrate(std::move(cfg), segments, &result.samples, {});
    result.initial = std::move(summary.initial);
    result.volume_initial_ml = summary.volume_initial_ml;
    result.volume_max_residual_ml = summary.volume_max_residual_ml;
    result.prescribed = std::move(summary.prescribed);
    return result;
}

TransientSummary stream_transient(Config cfg, const std::vector<TransientSegment>& segments,
                                  const TransientObserver& observe) {
    if (!observe) throw std::invalid_argument("Missing transient observer");
    return integrate(std::move(cfg), segments, nullptr, observe);
}

TimeCourseSummary stream_time_course(Config cfg, const TransientObserver& observe) {
    if (!cfg.time_course || !observe || cfg.cuff_protocol)
        throw std::invalid_argument("Time course requires a fixed duration, an observer and no cuff");
    const auto plan = *cfg.time_course;
    plan.validate();
    cfg.time_course.reset();
    TimeCourseSummary result;
    TransientSample selected;
    std::vector<double> net(cfg.branches.size()), forward(cfg.branches.size());
    double previous = 0;
    int index = 0;
    result.integration = stream_transient(std::move(cfg),
        {{plan.duration_s,static_cast<std::size_t>(plan.total_steps),{}}}, [&](const auto& sample) {
        const auto& y = sample.state;
        const double h = sample.time_s-previous;
        previous = sample.time_s;
        for (std::size_t j = 0; j < net.size(); ++j) {
            net[j] += h*(y.qmean.empty() ? y.q[j] : y.qmean[j]);
            forward[j] += h*(y.qforward.empty() ? std::max(0.,y.q[j]) : y.qforward[j]);
        }
        if (++index < plan.first_sample || (index-plan.first_sample)%plan.sample_every) return;
        selected = sample;
        selected.state.qmean.resize(net.size());
        selected.state.qforward.resize(net.size());
        const double interval = sample.time_s-result.last_sample_s;
        for (std::size_t j = 0; j < net.size(); ++j) {
            selected.state.qmean[j] = net[j]/interval;
            selected.state.qforward[j] = forward[j]/interval;
            if (!std::isfinite(selected.state.qmean[j]) || !std::isfinite(selected.state.qforward[j]))
                throw std::domain_error("Nonfinite time course mean flow");
            net[j] = forward[j] = 0;
        }
        result.last_sample_s = sample.time_s;
        ++result.output_samples;
        observe(selected);
    });
    return result;
}

} // namespace eon::cardio
