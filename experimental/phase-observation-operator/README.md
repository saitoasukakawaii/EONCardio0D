# DOYLE-04G6F-A: matrix-free observation sensitivity operator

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

The transpose reuses the existing adjoint without changing its implementation:
one additional qualified primal orbit and two reverse sweeps per transpose
action. This is matrix-free in observation/parameter space, not in the
small state-space linear solves; neither the observation Jacobian nor its
normal matrix is formed. The current implementation does not share the
cached trajectory with the adjoint's reverse sweeps. No end-to-end speedup
or memory benchmark is claimed. Priors are not used to infer data rank,
and the operator itself does not report a complete singular spectrum.
Integration with an iterative trust-region optimizer and independent
scalability qualification are subsequent work.

## Qualification

The new synthetic two-phase test has 100 weighted observation rows and
four parameter coordinates (log resistance, global compliance, phase-local
compliance and additive reference volume), with both BE and trapezoidal
schemes. It compares against explicit adjoint rows assembled in small
batches, independently generated central finite-difference directions,
the transpose dot-product identity, and the symmetric positive semidefinite
Gauss-Newton action and energy identity. Zero directions/weights, closed
branches, invalid dimensions, overlapping coordinates and the observation
cap are checked.

    cmake -S experimental/phase-observation-operator -B build-phase-observation-operator -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-observation-operator --config Release
    ctest --test-dir build-phase-observation-operator -C Release -V --output-on-failure

Exact-head Linux and Windows targeted qualification is required before
merge. No accepted historical literature case is rerun. This is not a
global identifiability, clinical validation or production-scale performance
certificate.
