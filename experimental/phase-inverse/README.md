# DOYLE-04G4: bounded fixed-clock periodic inverse

Opt-in C++17 target `EON::PhaseInverse`. This module consumes the already
qualified `periodic_adjoint` without modifying the phase network, tangent or
adjoint kernel. It is an experimental, deterministic local inverse solver,
not a general clinical calibration or global-identifiability certificate.

## Problem definition

Each coordinate z has a user-defined initial value, finite lower/upper bounds,
positive scale s, prior z_prior and nonnegative regularization weight lambda.
Resistance and compliance are transformed as base * exp(s*z), so their local
relative adjoint derivatives are multiplied by s. Reference volume uses
base + s*z (s is in mL). Global and phase-local coordinates targeting the
same storage quantity may not overlap. Transform endpoints are validated;
periodic admissibility is checked at evaluation time.

The aggregate weighted least-squares objective is

    F(z) = 0.5 sum_i w_i (h_i(z)-target_i)^2
           + 0.5 sum_j lambda_j (z_j-z_prior_j)^2.

The observation terms use explicit exact (phase, step) locations, including
one-sided scheduled switches, and the native signed cumulative transport.
Weights are explicit and must account for observation units and uncertainty;
there is no hidden normalization. The fixed inventory, grid, schedules and
other admissibility limits are inherited from the adjoint module. At least
one positive data weight is required. Up to 64 disjoint parameter coordinates
are allowed, subject to the existing adjoint term and work budgets.

## Algorithm and result semantics

One aggregate objective evaluation calls one periodic primal orbit and two
adjoint reverse sweeps. Spectral projected gradient uses the BB1 step
estimate and monotone Armijo backtracking with projection into the box.
Non-admissible trial evaluations are rejected, counted, and the most recent
diagnostic is retained. An invalid initial point raises instead of returning
an apparently successful fit. The result reports transformed Config, scaled
coordinates, data and regularization losses, full gradient, monotone accepted
objective history and evaluation counts. Convergence means that

    norm_inf(z - project_box(z - grad F)) <= gradient_tolerance.

An active optimum can therefore have a nonzero raw gradient. Iteration,
evaluation and line-search limits are separate non-convergence statuses.
The last accepted feasible iterate is retained. This method is local; poor
conditioning may cause a budget or line-search stop. No claim of global
uniqueness, local rank or uncertainty is made. Explicit observability/rank
diagnostics, EONOpt integration and YAML/CLI/GUI remain separate work.

## Targeted acceptance

The test defines independent primal-generated observations, fits three
parameters with BE and trapezoidal integration, checks held-out pressure,
monotone loss, the coordinate error and projected-gradient closure. Eight
central-FD comparisons cover non-unit log scales, additive reference volume
and regularization. Separate tests exercise active-bound KKT behavior,
budget termination and malformed/overlapping input rejection. CI runs only
this new test on Linux and Windows; no historical literature case is rerun.

    cmake -S experimental/phase-inverse -B build-phase-inverse -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-inverse --config Release
    ctest --test-dir build-phase-inverse -C Release -V --output-on-failure
