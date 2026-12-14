# Independent synthetic benchmark numerical reference

The oracle is a standalone Python standard-library implementation. It
reconstructs the exact fixture topology, pressure laws and discrete
affine time step used by benchmark.cpp, composes a full-space period
map, and enforces the prescribed inventory in place of the redundant
last periodic equation. It independently integrates signed branch
transport with the selected time discretization. No production C++
solver, tangent, adjoint or Jacobian assembly is imported or executed.

The oracle builds weighted observation sensitivity columns using centered
finite differences with two perturbation sizes (2e-5 and 1e-5). It then
applies J^T(Jd) plus the declared diagonal penalty to the same direction
sequence used in the native benchmark. The two reference resolutions must
agree within 2e-7 times the declared scale; every retained native action
must agree with the fine reference within 2e-6 times the declared scale.

Run the reference-only regressions:

    python -B -m unittest discover -s experimental/phase-operator-benchmark -p test_independent_oracle.py -v

Verify a retained native schema-2 report after its existing metadata,
binary digest and three-way evidence verification:

    python -B experimental/phase-operator-benchmark/independent_oracle.py benchmark-evidence/dimension-smoke.json
    python -B experimental/phase-operator-benchmark/independent_oracle.py benchmark-evidence/observation-capacity.json

A reference-only local execution passed four tests, including eight
scenario combinations (4/15/64 parameters at 100 rows and 4 parameters at
4096 rows, both BE and trapezoidal). Maximum difference between the two
finite-difference curvature references was 9.886515234952542e-09. The
analytic equilibrium test also verifies pressure, volume, zero transport
and a log-compliance derivative. A deliberately identical but incorrect
result across all three synthetic receipt modes was rejected.

Tested source blob SHA-1:
- independent_oracle.py: 3e3920e1c66a5d0f0fab1e7066e2f12f46c7b848
- test_independent_oracle.py: 9ea89417717830ab216be0e765e250e4c02bcfb8

The reference-only result is not a comparison against compiled native
outputs or a hardware timing measurement. The native benchmark evidence
is still required. This oracle deliberately supports only the synthetic
benchmark fixture, not arbitrary physiological network jobs. The oracle is integrated into the narrowly scoped benchmark CI. Each
native campaign must pass the independent report verifier and this
finite-difference reference before its pending report is promoted.
No historical literature simulations are required.
