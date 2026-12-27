#include <eoncardio0d/core.hpp>

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace eon::cardio {

void replace_rcr_with_r(Config& cfg, const std::string& bed, const std::string& reservoir) {
    // Work on a copy so a failed replacement never mutates the caller's model.
    Config next = cfg;
    auto find = [](auto& list, const std::string& key) {
        auto match = [&](const auto& item) { return item.name == key; };
        if (std::count_if(list.begin(), list.end(), match) != 1)
            throw std::invalid_argument("expected exactly one '" + key + "'");
        return std::find_if(list.begin(), list.end(), match);
    };
    auto removed = find(next.nodes, bed);
    auto target = find(next.nodes, reservoir);
    auto in = find(next.branches, bed + ".in");
    auto out = find(next.branches, bed + ".out");
    auto plain_r = [](const Branch& b) {
        return b.r > 0 && b.l == 0 && b.k == 0 && b.qinit == 0 && !b.valve &&
               b.cq == 0 && !b.dynamic_valve && !b.bed && !b.cuff_resistor && !b.prescribed_flow;
    };
    // A matching pair of port names alone does not make a linear RCR.
    if (removed == target || removed->activation != Activation::passive ||
        removed->beta != 0 || removed->s != 0 || removed->slope != 0 || removed->cuff_wall ||
        target->activation == Activation::junction || target->activation == Activation::pressure ||
        target->activation == Activation::mynard || target->pressure_law || target->cuff_wall ||
        !plain_r(*in) || !plain_r(*out) ||
        in->to != bed || out->from != bed || in->from == bed || out->to == bed ||
        in->from == out->to)
        throw std::invalid_argument("invalid RCR replacement for '" + bed + "'");
    for (const auto& d : next.diaphragms)
        if (d.atrium == bed || d.ventricle == bed)
            throw std::invalid_argument("Cannot remove a diaphragm port: " + bed);
    for (const auto& boundary : next.boundaries)
        if (boundary.kind != BoundaryKind::transfer && boundary.name == bed)
            throw std::invalid_argument("Cannot remove a driven storage node: " + bed);
    for (const auto& layer : next.coronary)
        if (reservoir == layer.name + ".a" || reservoir == layer.name + ".v")
            throw std::invalid_argument("Cannot transfer volume to a coronary layer: " + reservoir);
    in->name = bed;
    const auto column = flow_column(*in);
    for (auto it = next.branches.begin(); it != next.branches.end(); ++it) {
        if (it == in || it == out) continue;
        if (flow_column(*it) == column || it->from == bed || it->to == bed)
            throw std::invalid_argument("RCR branch conflict at '" + bed + "'");
    }
    target->vinit += removed->vinit;
    target->v0 += removed->v0;
    in->to = out->to;
    in->r += out->r;
    if (!std::isfinite(in->r) || !std::isfinite(target->vinit) || !std::isfinite(target->v0))
        throw std::invalid_argument("RCR replacement overflow");
    if (target->beta > 0 && !(target->beta*target->ep*(target->vinit - target->v0) < 1))
        throw std::invalid_argument("RCR replacement overfills reservoir: " + reservoir);
    next.nodes.erase(removed);
    next.branches.erase(out);
    cfg = std::move(next);
}

} // namespace eon::cardio
