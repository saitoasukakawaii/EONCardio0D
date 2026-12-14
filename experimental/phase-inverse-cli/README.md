# DOYLE-04G6A: native periodic inverse YAML/CLI

Experimental standalone executable using the accepted EON::PhaseInverse.
It is not the existing general eon-cardio0d CLI and does not integrate EONOpt.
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
- options: optional mapping overriding gradient_tolerance, max_iterations,
  max_evaluations, max_backtracks. Default limits are inherited from the
  optimizer. All numeric values are unquoted and finite.

All listed fields are required except options and its members. The
adjoint work and admissibility limits still apply.

## JSON result and exit codes

Standard output is a structured JSON result containing the final scaled
coordinates, gradient, separate data and regularization losses, projected
gradient closure, objective history, evaluation/iteration counts and
termination status, fitted model, and predictions/targets/residuals for
training and holdout rows. A separate native primal pass recovers these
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
Windows CI must both pass before merge. Rank diagnostics, general EONOpt
integration, full provenance hashing, CLI packaging/Unicode path handling
and GUI integration are separate work.
