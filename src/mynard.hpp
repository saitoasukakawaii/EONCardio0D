#pragma once
#include <eoncardio0d/cardio.hpp>

namespace eon::cardio::detail {
constexpr double cgs_per_mmhg = 1333.22;
void linear_solve(std::vector<double>& jac, std::vector<double>& rhs, std::vector<double>& scale);
double hill(double age, const Node& chamber);
double peak_hill(double period, const Node& chamber);

// Algebraic RK4 branches. da and db are pressure partials, not a single
// conductance: T16 also depends on the absolute upstream pressure.
struct Flux { double q, da, db; };
Flux flux(const Branch& b, double pa, double pb, double theta, bool bounded);
} // namespace eon::cardio::detail
