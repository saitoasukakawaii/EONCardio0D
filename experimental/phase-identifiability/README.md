# DOYLE-04G5: local weighted sensitivity and identifiability

Opt-in C++17 target `EON::PhaseIdentifiability`. Uses the accepted periodic
adjoint independently of the experimental inverse optimizer. The existing
phase network, tangent and adjoint sources are unchanged.

For each exact observation h_i and explicit nonnegative weight w_i, construct
the row J_ij = sqrt(w_i) * dh_i/dz_j at the supplied network configuration.
The coordinate derivative is relative for R/C (local log coordinate) and
additive for reference volume (mL); a user-supplied positive scale multiplies
each derivative. The coordinate definition matches the bounded inverse
module. Global and phase-local definitions cannot overlap. Fixed inventory,
fixed phase schedule and fixed time grid are inherited from the primal
and adjoint solvers. Exact one-sided event observations and cumulative signed
transport are supported. Priors and regularization are explicitly excluded.

One accepted primal orbit is shared across the observation objectives; each
row uses two reverse sweeps. The existing adjoint work budget applies,
including the limit of 16 observation objectives and 64 parameter coordinates.
The returned observations are unweighted values and the returned matrix is
weighted and scaled. No implicit normalization is applied.

One-sided Jacobi SVD operates on the rectangular sensitivity matrix directly
without forming the normal matrix. Wide matrices are transposed internally.
The report contains min(number of observations, number of parameters)
singular values in descending order, numerical rank, parameter nullity,
applied cutoff, Jacobi sweep count and full-column condition number.
The cutoff is max(absolute cutoff, relative cutoff * largest singular value).
The default relative cutoff is 1e-8. Rank uses a strict greater-than comparison.
Full-column condition is infinite if the parameter rank is deficient.
Nonconvergence or nonfinite results raise an error instead of producing
an apparently valid rank.

These are local, scale- and observation-dependent diagnostics only.
A full-rank result does not establish global uniqueness or clinical validity;
a deficient result does not identify a unique null direction. Singular vectors,
uncertainty intervals, correlated observation errors and arbitrary-length
observation campaigns remain separate work. No priors are used to inflate rank.

Targeted tests cover analytic diagonal and correlated singular spectra,
duplicate columns, wide/zero matrices, explicit cutoffs, large magnitudes,
invalid inputs, and 48 weighted adjoint derivatives against independent
primal central FD across BE and trapezoidal integration. Separate fixtures
check repeated observations, closed flows and zero observation weights.
CI runs only the new qualification on Linux and Windows.

    cmake -S experimental/phase-identifiability -B build-phase-identifiability -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-identifiability --config Release
    ctest --test-dir build-phase-identifiability -C Release -V --output-on-failure
