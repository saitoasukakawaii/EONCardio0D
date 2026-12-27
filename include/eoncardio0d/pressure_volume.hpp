#pragma once

#include <eoncardio0d/diagnostics.hpp>

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace eon::cardio::diagnostic {

struct TwoPortBalance {
    std::size_t inlet, outlet; // Indices in Config::branches, in their configured orientations
    Transport inflow, outflow;
    double span_minus_net_ml;
    // Signed terms. Their sum reconstructs span_minus_net_ml.
    double inlet_term_ml, outlet_term_ml, seam_ml;
    double residual_ml;
};

// All samples are intraluminal pressure (mmHg) and stored volume (mL).
// The span is an extremum difference, independent of any valve flow.
struct PressureVolume {
    double pressure_min_mmhg, pressure_max_mmhg;
    double volume_min_ml, volume_max_ml, volume_span_ml;
    double pressure_change_mmhg, volume_change_ml;
    double path_work_j;
    std::optional<double> closure_correction_j, loop_work_j;
    std::size_t volume_min_step, volume_max_step; // First occurrence, with 0 at beat start
    std::optional<TwoPortBalance> balance;
};

enum class PathClosure { open, straight_chord };

// In-order intraluminal pressure and volume samples. This accumulator
// also accepts irregular and digitized paths without a synthetic clock.
// A straight chord is always an explicit choice. No data are reordered.
class PressureVolumePath {
    static constexpr double joule=133.322e-6;
    PressureVolume metrics_{};
    std::size_t count_=0;
    double p0_=0., v0_=0., last_dp_=0., last_v_=0., sum_=0., correction_=0.;

public:
    void append(double pressure_mmhg, double volume_ml) {
        const double p=pressure_mmhg, v=volume_ml;
        if (!std::isfinite(p) || !std::isfinite(v))
            throw std::invalid_argument("Invalid pressure-volume sample");
        if (!count_) {
            p0_=metrics_.pressure_min_mmhg=metrics_.pressure_max_mmhg=p;
            v0_=last_v_=metrics_.volume_min_ml=metrics_.volume_max_ml=v;
            count_=1;
            return;
        }
        // Anchor the integral at the initial pressure to reduce cancellation
        // with large pressure offsets. Use compensated summation.
        const double dp=p-p0_;
        const double term=-(.5*last_dp_+.5*dp)*joule*(v-last_v_)-correction_;
        const double next=sum_+term;
        const double correction=(next-sum_)-term;
        if (count_==std::numeric_limits<std::size_t>::max() ||
            !std::isfinite(next) || !std::isfinite(correction) || !std::isfinite(dp) ||
            !std::isfinite(std::max(metrics_.volume_max_ml,v)-std::min(metrics_.volume_min_ml,v)))
            throw std::overflow_error("Pressure-volume accumulation overflow");
        metrics_.pressure_min_mmhg=std::min(metrics_.pressure_min_mmhg,p);
        metrics_.pressure_max_mmhg=std::max(metrics_.pressure_max_mmhg,p);
        if (v<metrics_.volume_min_ml) {
            metrics_.volume_min_ml=v;
            metrics_.volume_min_step=count_;
        }
        if (v>metrics_.volume_max_ml) {
            metrics_.volume_max_ml=v;
            metrics_.volume_max_step=count_;
        }
        ++count_;
        correction_=correction;
        sum_=next;
        last_dp_=dp;
        last_v_=v;
    }

    std::size_t size() const noexcept { return count_; }

    PressureVolume summary(PathClosure closure=PathClosure::open) const {
        if (count_<2) throw std::invalid_argument("Need at least two pressure-volume samples");
        auto out=metrics_;
        out.pressure_change_mmhg=last_dp_;
        out.volume_change_ml=last_v_-v0_;
        out.volume_span_ml=out.volume_max_ml-out.volume_min_ml;
        out.path_work_j=sum_-p0_*joule*out.volume_change_ml;
        if (closure==PathClosure::straight_chord) {
            out.closure_correction_j=(p0_+.5*last_dp_)*joule*out.volume_change_ml;
            out.loop_work_j=sum_+.5*last_dp_*joule*out.volume_change_ml;
        }
        if (!(std::isfinite(out.path_work_j) && std::isfinite(out.closure_correction_j.value_or(0)) &&
              std::isfinite(out.loop_work_j.value_or(0))))
            throw std::overflow_error("Pressure-volume metric overflow");
        return out;
    }
};

// Signed external work along the actual accepted trajectory, including t=0.
// Only close a beat that passed the user's cycle criterion. A positive work
// corresponds to ejection at a higher pressure than filling. This does not
// estimate total pressure-volume area or the energy of the passive wall.
inline PressureVolume pressure_volume(const Result& result, std::size_t node) {
    PressureVolumePath path;
    const auto add=[&](const State& s) {
        if (node>=s.p.size() || node>=s.v.size())
            throw std::invalid_argument("Missing pressure-volume sample");
        path.append(s.p[node],s.v[node]);
    };
    add(result.beat_start);
    for (const auto& s:result.beat) add(s);
    return path.summary(result.converged ? PathClosure::straight_chord : PathClosure::open);
}

// Add an inventory breakdown only when the chamber's volume rate is exactly
// inlet minus outlet. A diaphragm, a source or a third port breaks that identity.
inline PressureVolume chamber_pressure_volume(const Config& cfg, const Result& result, std::size_t node) {
    const auto& chamber = cfg.nodes.at(node);
    auto pv = pressure_volume(result, node);
    if (chamber.activation == Activation::junction || chamber.activation == Activation::pressure ||
        chamber.activation == Activation::passive || pv.volume_span_ml == 0) return pv;
    for (const auto& d : cfg.diaphragms)
        if (d.atrium == chamber.name || d.ventricle == chamber.name) return pv;

    std::optional<std::size_t> inlet, outlet;
    for (std::size_t i=0; i<cfg.branches.size(); ++i) {
        const auto& b = cfg.branches[i];
        if (b.to == chamber.name) {
            if (inlet) return pv;
            inlet = i;
        }
        if (b.from == chamber.name) {
            if (outlet) return pv;
            outlet = i;
        }
    }
    if (!inlet || !outlet || *inlet == *outlet) return pv;
    TwoPortBalance b{};
    b.inlet = *inlet;
    b.outlet = *outlet;
    b.inflow = transport(result, b.inlet);
    b.outflow = transport(result, b.outlet);
    b.span_minus_net_ml = pv.volume_span_ml-b.outflow.net_ml;
    const auto high = pv.volume_max_step, low = pv.volume_min_step;
    // The excursion from maximum to minimum may cross t=T. Retain the
    // volume discontinuity between the observed end and start explicitly.
    if (high > low) b.seam_ml = pv.volume_change_ml;
    for (std::size_t k=0; k<result.beat.size(); ++k) {
        const auto& s = result.beat[k];
        const auto& q = s.qmean.empty() ? s.q : s.qmean;
        const bool emptying = high < low ? k >= high && k < low : k >= high || k < low;
        if (emptying) b.inlet_term_ml -= q.at(b.inlet)*result.dt;
        else b.outlet_term_ml -= q.at(b.outlet)*result.dt;
    }
    b.residual_ml = b.span_minus_net_ml-(b.inlet_term_ml+b.outlet_term_ml+b.seam_ml);
    if (!std::isfinite(b.residual_ml)) throw std::overflow_error("Chamber flow balance overflow");
    pv.balance = b;
    return pv;
}

} // namespace eon::cardio::diagnostic
