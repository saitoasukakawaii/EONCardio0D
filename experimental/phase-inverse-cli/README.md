# DOYLE-04G6A / 04G6E / 04G6G: unified periodic inverse YAML/CLI

Experimental standalone executable using the accepted EON::PhaseInverse.
It is not the existing general eon-cardio0d CLI. The default remains the
native adjoint optimizer; the real EONOpt adapters are optional.
The separate schema describes fixed-inventory, fixed-phase, affine-storage
resistive networks only. It must not be used as a clinical qualification.

## Build and run

Linux: install yaml-cpp, JsonCpp, pkg-config, a C++17 compiler and Python 3
(for tests). Windows: the repository-pinned dependency policy is enabled
by default. Configure the standalone subproject:

    cmake -S experimental/phase-inverse-cli -B build-phase-inverse-cli -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-inverse-cli --config Release
    ctest --test-dir build-phase-inverse-cli -C Release -V --output-on-failure

Run the example with the resulting eon-phase-inverse executable (under
Release/ for multi-configuration generators):

    ./build-phase-inverse-cli/eon-phase-inverse experimental/phase-inverse-cli/example.yaml

The program accepts one file, a single YAML document (JSON syntax is also
accepted by the YAML parser). No network requests or implicit parameter
estimates are made. Input size is limited to 1 MiB. Unknown and duplicate
mapping keys, missing or duplicate names, invalid numbers, overlapping
variables and invalid observation locations are rejected.

## Optional EONOpt build

The native-only build has no EONOpt dependency. To enable the three additional
optimizers, provide an explicit local EONOpt source tree (CMake 3.18 or newer)
and the Cardio0D pattern, explicit and matrix-free trust adapter headers:

    cmake -S experimental/phase-inverse-cli -B build-phase-inverse-cli-eonopt -DCMAKE_BUILD_TYPE=Release -DEON_PHASE_CLI_EONOPT=ON -DEONOPT_SOURCE_DIR=/path/to/EONOpt
    cmake --build build-phase-inverse-cli-eonopt --config Release
    ctest --test-dir build-phase-inverse-cli-eonopt -C Release -V --output-on-failure

The CI qualification pins EONOpt at
315722993c8b3865cdbdc69cbdb9a19514d5d5e7. All Cardio0D adapters are
built from the sibling modules in the same tested merge tree; missing
in-tree headers are a configuration failure. CI records the actual Git
blob hashes of the adapters, observation operator and shared cache. It never checks out an older adapter as
a fallback. The optional build links EONOpt::core without enabling
third-party optimization backends or unrelated EONOpt tests.

    eon-phase-inverse --capabilities

This prints a versioned JSON object listing which backends the actual
executable supports. A job requesting an unavailable backend fails with
exit 1; it never silently falls back to the native optimizer.

## Job schema, version 1

- inventory_ml: positive fixed total blood volume (mL).
- scheme: backward_euler or trapezoidal.
- nodes: 2 to 32 unique storage node names.
- branches: 1 to 256 named branches, each with from, to, resistance
  (mmHg s/mL) and explicit boolean forward_only.
- phases: named, ordered phases, each with duration_s, integer steps,
  complete storage entries (node, compliance in mL/mmHg, reference_volume
  in mL), and open_branches names. The name "*" is reserved.
- variables: kind (resistance, compliance, reference_volume), name (branch
  or node), phase (named phase or "*" for global; resistance must be global),
  scale, lower, upper, initial, prior and penalty. Coordinate transforms
  and validation follow EON::PhaseInverse: relative log R/C or additive
  reference volume, with explicit positive scales and box constraints.
- observations: unique id, named phase, integer step including step zero,
  kind (volume, pressure, flow, transport), name (node or branch), target,
  nonnegative weight and role (training or holdout). Units are native
  mL, mmHg, mL/s and signed cumulative mL, respectively. Transport resets
  only at the start of a cycle. Both one-sided scheduled event samples are
  represented separately. Up to 256 total observations for the original
  backends; up to 4096 total for eonopt_matrix_free_trust, still subject to
  the 1 MiB input cap and native work limits. Training needs positive
  weight. Holdouts never enter the objective, regardless of their weights.
- backend: optional native_adjoint (default), eonopt_pattern, eonopt_trust
  or eonopt_matrix_free_trust. The three EONOpt backends must be explicitly
  enabled at build time.
- options: optional mapping specific to the selected backend. Unknown or
  inapplicable options are rejected; defaults come from that backend.

| Backend | Permitted options |
| --- | --- |
| native_adjoint | gradient_tolerance, max_iterations, max_evaluations, max_backtracks |
| eonopt_pattern | gradient_tolerance, max_evaluations, initial_step, step_tolerance |
| eonopt_trust / eonopt_matrix_free_trust | gradient_tolerance, max_iterations, max_evaluations, max_actions, max_cg_iterations, cg_relative_tolerance, initial_radius, min_radius, max_radius, accept_ratio |

For example, an existing job can select the trust backend by adding
`backend: eonopt_trust` and replacing its options with
`{gradient_tolerance: 1e-7, max_evaluations: 100, max_actions: 1000}`.
The explicit trust adapter supports at most 16 training observations.
The matrix-free trust backend uses the cached observation operator, without
forming J or J^T J, and accepts up to 4096 total observations (including
holdout rows). Holdout rows never enter the fit. The original backends
retain their existing 256-total-row limit.
All numeric values are unquoted and finite. All listed fields are required
except backend, options and its members. The adjoint work and admissibility
limits still apply.

## JSON result and exit codes

Standard output is a structured JSON result containing the final scaled
coordinates, gradient, separate data and regularization losses, projected
gradient closure, objective history, evaluation/iteration counts and
termination status, fitted model, and predictions/targets/residuals for
training and holdout rows. The backend, stationary flag, gradient_tolerance
and optimizer object describe the actual stopping condition. The native
objective history and counters remain backward compatible. Diagnostics
unavailable from a backend are JSON null (not invented zero values).
Pattern mesh convergence without independent projected-gradient stationarity
is mesh_nonstationary, with exit 2. Trust-region action, radius, iteration
and evaluation limits are preserved. A trust stationarity mismatch is not
convergence. The explicit trust optimizer reports data-only rank and curvature
action counters; an unbounded condition number is JSON null. The matrix-free
optimizer reports null training_data_rank instead of constructing J for rank,
plus primal_trajectories, directional_actions and transpose_actions. For a
returned matrix-free result, primal_trajectories equals evaluations,
directional_actions equals curvature_actions, and transpose_actions equals
evaluations + curvature_actions. reporting_primal_trajectories is 1, outside
the optimizer budget. Retained training predictions must agree with the
separate reporting orbit. A separate native primal pass recovers these
predictions, checks cumulative transport against the cycle ledger and
checks the training loss against the optimizer. This reporting pass is
not an optimizer evaluation and is not included in its evaluation budget.

0 = converged; 2 = nonconverged (last accepted feasible result is still
reported); 1 = input, numerical or I/O failure, with a diagnostic on stderr.
Redirect stdout to a file if desired. Fitted model is a model fragment,
not a complete inverse job; it must be paired with explicitly chosen
variables and observations for a new fit.

## Qualification

Targeted Python standard-library test uses the analytic two-storage
equilibrium p=V/(C_a+C_b) with an independently known target and held-out
volume. It checks YAML and JSON syntax, both integration schemes, holdout
isolation, evaluation-limit output, fitted model fields and malformed
inputs. No previously accepted literature cases are rerun. Linux and
Windows CI must both pass before merge. The backend dispatch regression checks explicit and default native selection,
unavailable/unknown backend rejection, backend-specific options, analytic
recovery in both integration schemes, holdout isolation, mesh-only stops,
and evaluation/action budgets. The CI executes both the native-only and
EONOpt-enabled configurations. The EONOpt adapter PRs #111, #113 and #122 have been accepted and merged.
The new CLI path exercises 100-row analytic recovery in both schemes,
holdout isolation, work accounting, action-limit receipts, 4096-total-row
single-evaluation reporting and rejection of 4097 rows. The latter is
capacity qualification, not a full-scale optimization speed claim. The
unified integration requires its own dual-platform qualification. Generalized diagnostics for all
backends, full provenance hashing, CLI packaging/Unicode path handling and
GUI integration remain separate work.

## Explicit local sensitivity qualification

Use `eon-phase-inverse --sensitivity JOB.yaml` to compute a bounded weighted
training Jacobian at the job's declared initial coordinates, without fitting.
The report is local design information, not fitted parameter uncertainty.
The separate `analyze_sensitivity.py` verifier requires NumPy and only emits
conditional Gaussian covariance under an explicit noise scale, full rank,
and interior unregularized coordinates.

The dynamic oracle (`test_sensitivity_dynamic.py EXE`) independently solves a
scalar fixed-inventory two-storage, two-phase discrete periodic map and uses
complex-step differentiation of that analytic map. Both backward Euler and
trapezoidal schemes are exercised with three nonzero, differently scaled
resistance/compliance/reference-volume coordinates, one-sided phase samples,
24 training rows in two adjoint batches, zero weights, an interleaved holdout,
and signed cumulative transport. Prediction, weighted Jacobian, singular
values and conditional covariance are checked; the 65-row diagnostic cap is
also tested. These are two small synthetic orbits per executable build, not
literature replay, optimization, physiological validation or global UQ.
CI runs the oracle on native-only and EONOpt-enabled builds on both platforms.

## Manufactured nonlinear inverse recovery (DYN-02)

`test_inverse_dynamic.py EXE native|integrated` generates noiseless targets
from the independent two-phase scalar periodic map, not the native solver.
It uses the same 16-row training objective and three scaled coordinates for
native projected-gradient, explicit EONOpt trust and matrix-free trust.
The truth is (0.23, -0.15, 0.35), the start is (0.10, -0.05, 0.20), and both
are inside the prescribed bounds. Both time schemes, mixed observation
kinds, zero weights and a deliberately adversarial high-weight holdout are
covered. Acceptance checks independent predictions, loss, complex-step
Jacobian/gradient, projected stationarity, physical parameter transforms,
backend-specific counters, monotonic native history and the one-evaluation
nonconvergence receipt. This is local synthetic inverse qualification,
not a claim of global uniqueness, clinical validation or general UQ.
Pattern-search remains covered by its existing equilibrium tests; this new
nonlinear fixture specifically qualifies the three differentiable backends.

## Bounded local profile likelihood (DYN-03)

    eon-phase-inverse --profile JOB.yaml INDEX SIGMA Z0 Z1 [Z...]

INDEX is the original zero-based coordinate index; SIGMA is an explicitly
declared positive common noise scale. Positive observation weights must be
inverse relative variances, so Var(y_i)=SIGMA^2/weight_i; zero-weight rows
and holdouts do not enter the likelihood. All parameter penalties must be
zero. A full baseline fit is attempted once, then at each of 2-9 strictly
increasing in-bounds coordinates the exact fixed transform is absorbed into
the base model and only the remaining nuisance variables are optimized.
Each point starts from the original nuisance initial coordinates; no
automatic restarts, continuation, narrow-bound approximations or fallback.
Native projected-gradient, explicit trust and matrix-free trust are supported.

The distinct version-1 eon-phase-profile-likelihood report includes full
baseline fit, original grid and coordinate layout, per-point nuisance fit
and full coordinates, raw data-loss difference and conditional -2 log LR
(2*delta_loss/SIGMA^2). A nonconverged baseline stops before any conditional
fit; nonconverged/error points remain diagnostic with null likelihood ratio.
If any stationary point lies below baseline beyond 1e-10 times the larger of
1 and the two loss magnitudes, all ratios are withheld; tiny negative
roundoff is recorded and only the ratio is clamped to zero. Exit 0 means
complete local grid, 2 means incomplete/inconsistent, 1 means invalid
request or baseline failure. There is no chi-square threshold, interpolation,
confidence interval or global-optimum claim.

Initial limits: 2-16 variables, 1-16 training rows, at most 64 total rows,
2000 phase samples (including one-sided starts), aggregate declared optimizer
evaluation/action budgets <=8192/20000 including the baseline. Reporting
orbits are outside optimizer counters. Specify suitable per-fit options.
The new analytic quadratic fixture has an exact active nuisance-bound
solution and validates all three differentiable backends. Two dynamic
conditional fixtures validate resistance/compliance elimination against
the independent scalar-map reference on the two trust backends. CI performs
both builds on Linux and Windows. No prior large literature case is rerun.

## Offline profile threshold and fitted-point correlation review (DYN-04)

    python review_profile.py original-job.json profile.json --level 0.95
    python review_profile.py original-job.json profile.json --sensitivity fitted-sensitivity.json --level 0.95

Use the original JSON-form job (YAML syntax is not accepted by this offline
reader), and retain the native profile report. The reader checks the original
coordinate transforms and full model structure, observation IDs/roles/weights
and targets, training loss reconstructed from reported predictions, projected
stationarity, the exact fixed/nuisance coordinates, and the native loss
differences and likelihood ratios. It hashes the actual supplied bytes.
It does not independently recompute the native trajectory or authenticate
which executable generated the report.

The nominal chi-square-one threshold is the squared two-sided standard normal
quantile. The result lists separate runs of compatible *sampled* grid points,
threshold-crossing brackets and explicitly heuristic linear crossing estimates.
Grid-edge and parameter-bound censoring are distinguished; disconnected
sampled runs stay separate. There is no extrapolation or certified confidence
interval, including when no grid point qualifies. Stationary local fits and
finite grids do not establish global minima, continuity of the accepted set,
or asymptotic likelihood regularity. Incomplete/inconsistent profiles
withhold all threshold and covariance summaries (exit 2); malformed or
mismatched inputs fail with exit 1; a completed offline review exits 0.

Optionally copy the original job, replace only initial coordinates with the
baseline fit coordinates, and obtain a separate native --sensitivity report
at that exact point. The offline reviewer matches coordinate metadata,
training identities and predictions before using the existing independent
SVD verifier with the profile's explicit noise scale. Local covariance,
correlation and Wald intervals are available only for full-rank interior
unregularized coordinates. They remain linearized diagnostics, not nonlinear
profile intervals. Matching fields and file hashes do not authenticate source
identity. Rank-deficient and bound-active cases retain null covariance and
correlation. No noise scale is estimated from residuals.

CI checks synthetic disconnected, censored, incomplete and mutated receipts
without numerical solves, and applies the review to the existing DYN-03
actual reports with no additional profile optimization. One small native
sensitivity diagnostic at the fitted quadratic point checks the correlation
against the analytic information matrix on both platforms.

## 06K · Opt-in regularization and fitted local spread

    eon-phase-inverse --uncertainty phase-inverse-job.json 0.02 > report.json

Use the same positive sigma in the 0D phase job editor and command.
For weighted residual standard deviation sigma and independent Gaussian
prior SD tau in z coordinates, the editor can explicitly set each
penalty to (sigma/tau)^2. Prior centers stay unchanged. The native fit
uses the job penalties exactly as supplied. Sigma sets the report scale
and never changes a fit. Per-variable penalties remain editable.

The additional post-fit adjoint pass uses training data only, with the
same work limits as --sensitivity (up to 64 rows). Matrix-free jobs
are excluded. No ordinary invocation requests this pass. The result
viewer displays data and augmented ranks separately. Local SDs are
sigma times the square roots of the diagonal of the inverse of
Jᵀ W J + diag(penalty), computed using Givens QR and triangular solves.
They are withheld for nonstationary or unconverged fits, exact active
bounds or insufficient augmented rank. A prior may supply missing
directions without making them identifiable from observations.

This is a local approximation in the native z coordinates. Native jobs
use weighted prediction differences. The 06J experiment used log
observations and source-relative shifts. Do not transfer its numerical
penalties without reconciling units and transforms. Boundary truncation,
shrinkage bias and nonlinear coverage are not modeled.

## 06L · Nonlinear parametric bootstrap

    eon-phase-inverse --bootstrap phase-inverse-job.json 0.02 500 61012 > bootstrap.json

Arguments after the job are the known weighted noise SD, number of
refits (100–2000), and unsigned 32-bit seed. Cost grows with the number
of refits. The baseline uses the same restrictions as --uncertainty,
with at most 16 coordinates and at least one positive training weight.
Use the same units and weights as the fit. The 500 draws here illustrate
the interface and give limited precision in the tails.

Each positive-weight training target is its fitted prediction plus
independent Gaussian noise with SD sigma/sqrt(weight). Draws follow job
order using MT19937, two open-unit midpoint uniforms per Box–Muller
cosine draw. Holdouts and zero weights consume no draws. Every nonlinear
fit reuses the original backend, starts, priors, penalties and bounds.
Cross-platform math and optimizer rounding can vary.

The ordinary fit and local uncertainty fields accompany the bootstrap
samples. Marginal 2.5%, 50% and 97.5% percentiles interpolate sorted
z values at (N−1)p. Exact bound hits are counted. Load the original job
and bootstrap report together on the native result page. It recalculates
the quantiles from samples and shows each interval on its coordinate box.
The shaded range describes estimator variability under this noise model.
No simultaneous, bias-corrected, global-identification or clinical coverage
claim is made. Regularization and active bounds can distort coverage.

An ineligible baseline or first nonstationary/unconverged refit ends
with exit 2, null intervals and the successful prefix only. Invalid input,
numerical exceptions or I/O errors exit 1. Ordinary fit and sensitivity
modes remain separate and do not resample.

## 06M · Parallel refits, progress and recovery

    eon-phase-inverse --bootstrap phase-inverse-job.json 0.02 500 61012 4 bootstrap-state > bootstrap.json

After the seed, optionally supply 1–16 workers and then a private
checkpoint directory. Omit the directory to run without persistence.
Omit both for the original quiet serial interface. With a worker count,
stderr reports completed blocks, for example `bootstrap 32/500 restored`
or `bootstrap 48/500 computed`. Only the final report goes to stdout.

Rerun the same command after interruption. The baseline is recomputed.
Workers may change. The controller generates noise in the original
order even for reused blocks, runs isolated fits on disjoint slots and
collects them in sample order. A failure discards subsequent results
from that block. No partially computed block is committed. Up to 16
refits per interruption can need recomputation. Parallelism applies
only to refits, bounded by the 16-sample block size.

Use a fresh directory per job and only one process per directory.
Completed blocks are closed and renamed within that directory. An
interrupted staging directory is ignored. Checksums cover the block
contents and a run identifier derived from job bytes, baseline report
(including sigma), seed, count and format version. Mismatched or
damaged committed blocks fail closed. For recovery use the same build
and environment. Checksums detect accidental changes, do not authenticate
files and do not identify the executable. Store checkpoints as private
simulation data. This is process interruption recovery, without a
power-loss durability guarantee.

The result viewer computes Pearson correlations from paired z samples
of complete runs with multiple coordinates. Blue indicates positive
correlation, orange negative. Constant coordinates give undefined
entries. The exported diagnostics include the matrix in job order.
These empirical associations can reflect priors, bounds and noise.

## 06N · Managed bootstrap on localhost

From the repository root run the loopback service with a private workspace
and a CLI built with bootstrap support. Choose a timeout for the whole run.

    python gui/phase_inverse_server.py --exe build-spread/eon-phase-inverse --workspace local-jobs --timeout 1800

Open the printed loopback URL. Select the original JSON job and enable
**并行 Bootstrap**. Enter the noise scale, count, seed and workers. Check
the original observation weights first. The browser shows completed and
restored samples separately. Reloading the page only queries the service.

After cancellation, timeout or interruption, use **从检查点恢复** when
at least one block exists. Only the worker count can change. The service
checks the submitted bytes and executable digest and copies all available
blocks into a new job directory, including those after gaps. The recovery
button counts candidate samples, including a short final block. Missing
blocks are recomputed in draw order. The native CLI checks block integrity
and run identity before reuse. The original task and its receipt remain
available. Each new attempt uses one of the workspace's 32 task slots.
If no blocks were committed, explicitly start a fresh job.
After a service crash the existing manual stale-owner check still applies.

Download submitted.json and result.json and open them on the result
diagnostics page for percentile plots and correlations. Exit 2 may carry
a converged baseline with incomplete bootstrap diagnostics. Cancelled
tasks never publish partial stdout as result.json.
