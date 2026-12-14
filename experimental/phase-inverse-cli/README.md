# DOYLE-04G6A / 04G6E: unified periodic inverse YAML/CLI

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

The native-only build has no EONOpt dependency. To enable the two additional
optimizers, provide an explicit local EONOpt source tree (CMake 3.18 or newer)
and the Cardio0D pattern and trust adapter headers:

    cmake -S experimental/phase-inverse-cli -B build-phase-inverse-cli-eonopt -DCMAKE_BUILD_TYPE=Release -DEON_PHASE_CLI_EONOPT=ON -DEONOPT_SOURCE_DIR=/path/to/EONOpt
    cmake --build build-phase-inverse-cli-eonopt --config Release
    ctest --test-dir build-phase-inverse-cli-eonopt -C Release -V --output-on-failure

The CI qualification pins EONOpt at
315722993c8b3865cdbdc69cbdb9a19514d5d5e7. Both Cardio0D adapters are
built from the sibling modules in the same tested merge tree; missing
in-tree headers are a configuration failure. CI records the actual Git
blob hashes of both adapters. It never checks out an older adapter as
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
  represented separately. Up to 256 observations; training needs positive
  weight. Holdouts never enter the objective, regardless of their weights.
- backend: optional native_adjoint (default), eonopt_pattern or eonopt_trust.
  Both EONOpt backends must be explicitly enabled at build time.
- options: optional mapping specific to the selected backend. Unknown or
  inapplicable options are rejected; defaults come from that backend.

| Backend | Permitted options |
| --- | --- |
| native_adjoint | gradient_tolerance, max_iterations, max_evaluations, max_backtracks |
| eonopt_pattern | gradient_tolerance, max_evaluations, initial_step, step_tolerance |
| eonopt_trust | gradient_tolerance, max_iterations, max_evaluations, max_actions, max_cg_iterations, cg_relative_tolerance, initial_radius, min_radius, max_radius, accept_ratio |

For example, an existing job can select the trust backend by adding
`backend: eonopt_trust` and replacing its options with
`{gradient_tolerance: 1e-7, max_evaluations: 100, max_actions: 1000}`.
The trust adapter currently supports at most 16 training observations.
Holdout rows do not count toward that limit and never enter the fit.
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
convergence. The trust optimizer also reports data-only rank and curvature
action counters; an unbounded condition number is JSON null. A separate native primal pass recovers these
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
EONOpt-enabled configurations. The EONOpt adapter PRs #111 and #113 have been accepted and merged;
the unified integration requires its own dual-platform qualification. Generalized diagnostics for all
backends, full provenance hashing, CLI packaging/Unicode path handling and
GUI integration remain separate work.
