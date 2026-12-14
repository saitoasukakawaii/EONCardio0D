# DOYLE-04G6F-A/B: matrix-free observation operator and shared adjoint cache

Opt-in header-only C++17 target `EON::PhaseObservationOperator`, using the
accepted fixed-clock phase, tangent, adjoint and coordinate APIs. No existing
solver kernels, optimizer or CLI are modified.

For exact fixed-grid observations h_i with explicit nonnegative weight w_i,
J is the weighted observation derivative in the declared scaled coordinates:
J_ij = sqrt(w_i) * dh_i/dz_j. The operator supports up to 4096 observation
rows and 64 disjoint parameter coordinates, subject to the inherited
adjoint sample and work limits. It supports volume, pressure, instantaneous
flow, and signed cumulative transport, including separate one-sided
scheduled phase samples.

- values(): unweighted native predictions in input order.
- apply(d): weighted observation direction Jd, with all parameters combined
  into one physical direction before propagating the tangent.
- apply_transpose(w): weighted covector action J^T w, using a single
  aggregate linear objective in the accepted periodic adjoint.
- gauss_newton(d, penalty): J^T(Jd) + diag(penalty)d, where the nonnegative
  penalty is already defined in the scaled coordinates.

Construction accepts and caches one complete primal orbit, with the
signed transport ledger and per-phase state-space theta operators.
For apply(d), a zero-initial directional sweep determines the fixed-clock
period-map forcing. The fixed-inventory reduced solve supplies the periodic
initial derivative, and a second directional sweep obtains all requested
rows. Local transport, inventory and cycle closure are checked. No
parameter-by-parameter forward solves are required. Scheduled switches
preserve the volume/transport tangent and recompute pressure/flow tangents.

DOYLE-04G6F-B introduces CachedPeriodicAdjoint, which owns the immutable
qualified trajectory, phase reverse operators and reduced closure matrix.
Its evaluate(params, objectives) method reconstructs objective-specific
covectors and contracts them in two reverse sweeps without invoking the
primal periodic solver. The observation operator now shares this single
trajectory and the same per-phase inverse theta operators across both
actions, including repeated Gauss-Newton actions at one parameter point.
A changed network, inventory or grid requires a newly constructed cache.
No caller-supplied, unchecked trajectories are accepted. Each evaluation
checks parameter/objective dimensions and the adjoint work budget; failures
do not change the cached orbit.

The existing periodic_adjoint interface and its accepted source remain
unchanged. The experimental cache factors out the qualified reverse sweep
structure for independent testing before a future consolidation. This
implementation is matrix-free in observation/parameter space, not in the
small state-space linear solves; neither J nor its normal matrix is formed.
No end-to-end speedup or memory benchmark is claimed. Priors are not used
to infer data rank, and the operator does not report a complete singular
spectrum. Integration with an iterative trust-region optimizer and
independent scalability qualification are subsequent work.

## Qualification

The new synthetic two-phase test has 100 weighted observation rows and
four parameter coordinates (log resistance, global compliance, phase-local
compliance and additive reference volume), with both BE and trapezoidal
schemes. It compares against explicit adjoint rows assembled in small
batches, independently generated central finite-difference directions,
the transpose dot-product identity, and the symmetric positive semidefinite
Gauss-Newton action and energy identity. Zero directions/weights, closed
branches, invalid dimensions, overlapping coordinates and the observation
cap are checked. Cache-specific regressions compare fresh and cached adjoints,
change objective order and parameter subsets, alternate directional and
transpose actions, and verify reuse after rejected inputs without modifying
the cached trajectory. The test is a numerical equivalence gate rather than
a timing benchmark.

    cmake -S experimental/phase-observation-operator -B build-phase-observation-operator -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-observation-operator --config Release
    ctest --test-dir build-phase-observation-operator -C Release -V --output-on-failure

Exact-head Linux and Windows targeted qualification is required before
merge. No accepted historical literature case is rerun. This is not a
global identifiability, clinical validation or production-scale performance
certificate.
