# DOYLE-04G6F-C: matrix-free EONOpt Gauss-Newton trust inverse

Optional native C++17 target EON::PhaseMatrixFreeTrust. Uses the actual
EONOpt trust_newton implementation at pinned revision
315722993c8b3865cdbdc69cbdb9a19514d5d5e7. Depends on the shared phase
observation trajectory cache (DOYLE-04G6F-A/B). Independent of the
explicit-Jacobian trust adapter; no changes to the primary solver, native
inverse optimizer or YAML/CLI.

For each scaled parameter vector z, construct exactly one qualified
periodic trajectory and its observation operator. Use its unweighted
predictions h, weighted residuals r_i=sqrt(w_i)(h_i-target_i), and
the cached transpose action to evaluate

    f = 0.5 ||r||^2 + 0.5 sum_j penalty_j (z_j-prior_j)^2
    g = J^T r + diag(penalty)(z-prior).

EONOpt's trust-region truncated CG requests the Gauss-Newton action

    H_GN d = J^T(Jd) + diag(penalty)d

using the immutable accepted trajectory. No explicit observation
Jacobian or normal matrix and no parameter finite-difference columns
are built. Small state-space integration/closure operators remain
explicit. The Gauss-Newton model omits the residual second derivatives.

Both trial and accepted-curvature snapshots are kept separately, so a
rejected trial cannot replace the returned model. At most two completed
parameter-point caches are retained. Failed numerical evaluations throw,
rather than masquerading as finite penalties. No additional terminal
primal simulation is performed. Returned coordinates, objective and
gradient must agree with the retained native evaluation.

The result exposes separate counts of native evaluations, constructed
periodic trajectories, directional actions and transpose actions.
These are successful adapter call counts, not independently instrumented
wall-clock or memory measurements. For a successful return,

    trajectories = evaluations
    directional_actions = trust.actions
    transpose_actions = evaluations + trust.actions.

First-order projected KKT is independently reconstructed. A budget or
radius stop is not accepted convergence. No numerical rank or uncertainty
is inferred from stationarity; explicit small-matrix SVD or a qualified
matrix-free rank estimator must be used separately.

Supports up to 4096 training terms and 64 parameters subject to the
existing trajectory and adjoint work budgets. Observations are weighted
exact fixed-grid volume/pressure/flow/transport samples. Holdout reporting
and CLI/backend integration remain separate work.

## Build and targeted qualification

    cmake -S experimental/phase-matrix-free-trust -B build-phase-matrix-free-trust -DCMAKE_BUILD_TYPE=Release -DEONOPT_SOURCE_DIR=/path/to/EONOpt
    cmake --build build-phase-matrix-free-trust --config Release
    ctest --test-dir build-phase-matrix-free-trust -C Release -V --output-on-failure

The dual-platform CI pins EONOpt and disables unrelated tests/backends.
The synthetic equilibrium test checks a 100-row two-parameter recovery
for both BE and trapezoidal schemes, analytic curvature with nonunit
scales and priors, equivalence with the existing aggregate adjoint,
a deliberately rejected trust trial, active bounds, and independent
objective/action budgets. A single-evaluation 4096-row test checks
capacity, not full optimization performance or scalability. Repeated
equilibrium measurements are not independent clinical evidence.
No historical literature cases are rerun.

Merge the parent shared-cache PR first and require exact integrated-head
Linux/Windows qualification. No performance speedup, general
identifiability or clinical validation claim is made.
