#pragma once
#include <cmath>
#include <stdexcept>
#include <vector>

namespace local_spread {
using Rows = std::vector<std::vector<double>>;

// Compress [sqrt(W) J; sqrt(P)] to R without forming normal equations.
// The existing direct SVD can rank R even for 64 data rows plus 64 priors.
inline Rows triangular(const Rows& data, const std::vector<double>& penalty) {
    const auto n = penalty.size();
    if (!n || n > 64 || data.empty() || data.size() > 64)
        throw std::invalid_argument("Invalid uncertainty dimensions");
    Rows r(n, std::vector<double>(n));
    for (std::size_t i=0; i<n; ++i) {
        if (!std::isfinite(penalty[i]) || penalty[i]<0.)
            throw std::invalid_argument("Invalid coordinate penalty");
        r[i][i] = std::sqrt(penalty[i]);
    }
    for (auto row : data) {
        if (row.size()!=n) throw std::invalid_argument("Ragged sensitivity matrix");
        for (std::size_t i=0; i<n; ++i) {
            if (!std::isfinite(row[i])) throw std::overflow_error("Nonfinite sensitivity");
            if (row[i]==0.) continue;
            const double h = std::hypot(r[i][i],row[i]);
            if (!std::isfinite(h)) throw std::overflow_error("Uncertainty QR overflow");
            const double c=r[i][i]/h, s=row[i]/h;
            r[i][i]=h;
            for (std::size_t j=i+1; j<n; ++j) {
                const double old=r[i][j];
                r[i][j]=c*old+s*row[j];
                row[j]=c*row[j]-s*old;
                if (!std::isfinite(r[i][j])) throw std::overflow_error("Uncertainty QR overflow");
            }
        }
    }
    return r;
}

// Solve R^T x = sigma e_i. Its norm is the marginal SD in z.
inline std::vector<double> marginal(const Rows& r, double sigma) {
    if (!(sigma>0.) || !std::isfinite(sigma) || r.empty())
        throw std::invalid_argument("Invalid local spread input");
    const auto n=r.size();
    for (const auto& row : r)
        if (row.size()!=n) throw std::invalid_argument("Expected square factor");
    std::vector<double> sd(n);
    for (std::size_t i=0; i<n; ++i) {
        std::vector<double> x(n);
        for (std::size_t j=i; j<n; ++j) {
            double b=j==i ? sigma : 0.;
            for (std::size_t k=i; k<j; ++k) b-=r[k][j]*x[k];
            x[j]=b/r[j][j];
            sd[i]=std::hypot(sd[i],x[j]);
        }
        if (!(sd[i]>0.) || !std::isfinite(sd[i]))
            throw std::overflow_error("Unrepresentable coordinate spread");
    }
    return sd;
}
}
