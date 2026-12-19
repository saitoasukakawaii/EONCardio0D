#pragma once
#include <eoncardio0d/core.hpp>

namespace eon::cardio::detail {
constexpr double cgs_per_mmhg = 1333.22;
double hill(double age, const Node& chamber);
double peak_hill(double period, const Node& chamber);

} // namespace eon::cardio::detail
