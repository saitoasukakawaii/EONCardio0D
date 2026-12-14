# DOYLE-04G6C / 04H1A: joint inverse and data-identifiability diagnostics

Opt-in header-only C++17 target EON::PhaseInverseDiagnostics. Uses the
accepted bounded phase inverse and local weighted adjoint rank modules.
Neither accepted module nor the phase/tangent/adjoint kernels is changed.

fit_phase_inverse_diagnostics returns:
- The optimizer result, last accepted feasible coordinates, KKT measure,
  termination status, objective history, fitted model and evaluation counts.
- The initial and final training-only weighted Jacobians and rank reports,
  including singular values, nullity, cutoff and full-column condition.
- Final training residuals and separate native primal holdout predictions,
  residuals and weighted squared loss.

The initial diagnostic uses the configured initial coordinates, not the
untransformed baseline. Final diagnostics use the actual feasible result,
even after an evaluation-limit or iteration-limit stop. Training rank is
independent of optimizer convergence. Neither quadratic priors nor holdout
measurements enter the training data Jacobian. Rank is numerical, local and
dependent on coordinate scales, weights and the selected cutoff.

Up to 64 training rows and 64 holdout rows are supported. Training
observations are evaluated in batches of up to 16 adjoint objectives; every
batch performs its own qualified primal orbit, with two reverse sweeps per
row. The complete matrix is concatenated before computing its rank. Batch
ranks are not summed. Existing adjoint work limits apply per batch and
during optimization. Holdouts use a separate native primal pass and
signed-transport ledger check. Diagnostics are additional computations,
not counted against the optimizer evaluation budget. Diagnostic errors are
reported as exceptions, never as a successful or full-rank diagnosis.

## Qualification

Two-storage equilibrium has the exact relation p = V/(Ca+Cb), Va = Ca*p.
The deterministic noisy fixture uses 17 weighted pressure observations,
one independent volume observation in the second batch and a zero-weight
flow. The least-squares optimum and irreducible noise loss are analytic.
A deliberately conflicting held-out volume does not influence the fit.
The sparse fixture demonstrates converged regularized optimization with
only rank-one data for two parameters. A budget-limited fit is also
diagnosed without converting its status into convergence.

Run the targeted new test only:

    cmake -S experimental/phase-inverse-diagnostics -B build-phase-inverse-diagnostics -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-inverse-diagnostics --config Release
    ctest --test-dir build-phase-inverse-diagnostics -C Release -V --output-on-failure

Linux and Windows must pass before merging. No historical paper case is
rerun. This is not a global identifiability, stochastic noise-model,
parameter confidence interval or clinical validation certificate.
Wiring into the YAML/CLI, EONOpt and GUI is separate work.
