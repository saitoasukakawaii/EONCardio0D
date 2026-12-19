// Mynard & Smolich (2015), 0D elements only. DOI 10.1007/s10439-015-1313-8.
#include "mynard.hpp"
#include "branch_laws.hpp"
#include "stepper.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace eon::cardio {
namespace detail {
double hill(double t, const Node& c) {
    if (t <= 0) return 0;
    return 1 / (1 + std::pow(c.tau1/t, c.m1)) / (1 + std::pow(t/c.tau2, c.m2));
}

double peak_hill(double T, const Node& c) {
    // T9-T11. The log derivative with respect to log(t) is decreasing.
    // Locate its zero once, independently of the time-integration grid.
    double left = 0, right = T;
    for (int i=0; i<70; ++i) {
        const double t = (left+right)/2;
        if (c.m1/(1+std::pow(t/c.tau1,c.m1)) > c.m2/(1+std::pow(c.tau2/t,c.m2)))
            left = t;
        else
            right = t;
    }
    const double peak = hill(right,c);
    if (!(peak > 0 && std::isfinite(peak)))
        throw std::invalid_argument("Invalid Hill normalization at " + c.name);
    return peak;
}

} // namespace detail

// Simultaneously enforce T5-T8 at each RK stage, including dependence of
// instantaneous net outflows on pressure. No lagged atrial inflow or p*.
void Network::cardiac_pressure(State& y, detail::Stepper& work) const {
    const auto n = cardiac_.size();
    if (!n) return;
    y.ppc.resize(cfg_.hearts.size());
    for (std::size_t g=0; g<cfg_.hearts.size(); ++g) {
        const auto& d = cfg_.hearts[g];
        double v = d.vextra;
        for (std::size_t i=0; i<4; ++i) v += y.v[cardiac_[4*g+i]];
        y.ppc[g] = d.kpc == 0 ? 0 : d.kpc*std::exp((v-d.vpc0)/d.phi);
        if (!std::isfinite(y.ppc[g])) throw std::runtime_error("Pericardial pressure overflow: "+d.name);
    }
    const auto& efw = work.elastance;
    auto& heart = work.heart;
    heart.pressure.resize(n);
    auto& jac = heart.pressure.jac;
    auto& rhs = heart.pressure.rhs;
    auto& out = heart.out;
    auto& deriv = heart.deriv;
    auto& base = heart.base;
    auto& correction = heart.correction;
    out.resize(n);
    deriv.resize(n*n);
    base.resize(n);
    const auto assemble = [&]() {
        std::fill(out.begin(),out.end(),0);
        std::fill(deriv.begin(),deriv.end(),0);
        std::size_t k = 0;
        for (std::size_t j=0; j<links_.size(); ++j) {
            const auto [a,b] = links_[j];
            const auto& e = cfg_.branches[j];
            const auto ia = cardiac_index_[a], ib = cardiac_index_[b];
            const double angle = e.kp > 0 ? y.motion[k] : 0;
            if (e.kp > 0) k += 2;
            if (ia >= n && ib >= n) continue;
            // Inertial flows are differential states, held fixed within this solve.
            const auto f = e.l > 0 || e.dynamic_valve ? detail::Flux{y.q[j],0,0} :
                detail::algebraic_flux(cfg_, y, j, a, b, angle);
            auto add = [&](std::size_t i, double sign) {
                if (i >= n) return;
                out[i] += sign*f.q;
                if (ia < n) deriv[i*n+ia] += sign*f.da;
                if (ib < n) deriv[i*n+ib] += sign*f.db;
            };
            add(ia,1);
            add(ib,-1);
        }

        double norm = 0;
        for (std::size_t i=0; i<n; ++i) {
            const auto a = cardiac_[i], b = cardiac_[i^1];
            const auto& c = cfg_.nodes[a];
            const auto vent = i | std::size_t{2};  // LA->LV, RA->RV
            const double sep = c.kappa*efw[a] + cfg_.nodes[b].kappa*efw[b];
            const double mu = c.mu_av/detail::cgs_per_mmhg;
            const double nat = efw[a]*sep/(efw[a]+sep) - mu*out[vent];
            const double stressed = y.v[a]-c.v0;
            const double term = stressed*(1-c.ks*out[i]) + y.p[b]/sep;
            rhs[i] = y.ppc[i/4] + nat*term - y.p[a];
            if (!std::isfinite(rhs[i])) throw std::runtime_error("Invalid Mynard residual: "+c.name);
            norm = std::max(norm,std::abs(rhs[i]));
            for (std::size_t j=0; j<n; ++j)
                jac[i*n+j] = c.ks*stressed*nat*deriv[i*n+j] + mu*term*deriv[vent*n+j];
            jac[i*n+i] += 1;
            jac[i*n+(i^1)] -= nat/sep;
        }
        return norm;
    };

    double norm = assemble();
    for (int iter=0; norm > 1e-10; ++iter) {
        if (iter == 24) throw std::runtime_error("Mynard chamber pressure iteration limit");
        detail::linear_solve(jac,rhs,heart.pressure.scale);
        correction = rhs;
        for (std::size_t i=0; i<n; ++i) base[i] = y.p[cardiac_[i]];
        double alpha = 1;
        for (;;) {
            for (std::size_t i=0; i<n; ++i) y.p[cardiac_[i]] = base[i]+alpha*correction[i];
            const double next = assemble();
            if (next < norm) { norm = next; break; }
            alpha *= 0.5;
            if (alpha < 1e-8) throw std::runtime_error("Mynard pressure line search failed");
        }
    }
}
} // namespace eon::cardio
