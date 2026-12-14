# DOYLE-04G6D: EONOpt adjoint Gauss-Newton trust-region inverse

Optional native C++17 integration, using the pinned EONOpt
`trust_newton` implementation at revision
`315722993c8b3865cdbdc69cbdb9a19514d5d5e7`.
Independent of the pattern-search adapter. No change to the existing
phase solver, inverse module, CLI or normal build.

## Numerical contract

The inverse coordinates z, scales, bounds and prior penalty follow the
existing PhaseInverseProblem. Weighted observable derivatives J are
assembled by the accepted phase adjoint/identifiability module. For
r_i = sqrt(w_i) (h_i - y_i), the objective and gradient are

    f = 0.5 ||r||^2 + 0.5 sum_k lambda_k (z_k - prior_k)^2
    g = J^T r + diag(lambda) (z - prior)

The symmetric positive semidefinite Gauss-Newton action is

    H_GN d = J^T (J d) + diag(lambda) d

The full normal matrix is not formed. This is a Gauss-Newton
approximation, not the exact nonlinear Hessian. The Jacobian itself is
assembled explicitly, not a matrix-free tangent/adjoint operator.
One qualified periodic orbit and its observation adjoint rows are
shared across each value/gradient evaluation. The weighted Jacobian and
data-only rank are retained. Existing adjoint work limits apply; this
adapter supports at most 16 training observations and 64 parameters.
No prior rows are added to data-rank estimation.

EONOpt owns the box-constrained trust-region algorithm and Steihaug CG.
Hessian actions reuse the Jacobian of the current accepted point. The
latest trial and curvature base are retained separately so a rejected
trial cannot replace the returned model. Exact callback counts, gradient
and value identity are checked, and the projected gradient is recomputed
independently. No extra terminal simulation is performed. Stationary
means first-order box KKT only; rank deficiency remains explicit and no
global uniqueness or confidence-interval claim is made. Invalid model
evaluations throw rather than masquerading as valid finite penalties.
All EONOpt nonstationary termination reasons are preserved.

## Build

    cmake -S experimental/phase-eonopt-trust -B build-phase-eonopt-trust -DCMAKE_BUILD_TYPE=Release -DEONOPT_SOURCE_DIR=/path/to/EONOpt
    cmake --build build-phase-eonopt-trust --config Release
    ctest --test-dir build-phase-eonopt-trust -C Release -V --output-on-failure

The explicit local source checkout is required. CI uses the pinned
revision and disables unrelated EONOpt tests and optional backends.
The targeted synthetic two-storage equilibrium checks the analytic
weighted Jacobian, prior-augmented Gauss-Newton action, agreement with
the aggregate native adjoint objective/gradient, both integration
schemes, two-parameter recovery, evaluation/action limits, active
bounds, sparse data rank and malformed input. No historical paper case
is rerun. Linux and Windows exact-head acceptance remains required.
YAML/CLI selection, GUI integration, larger observation batching,
independent clinical/literature inverse cases and uncertainty estimates
are subsequent work.
