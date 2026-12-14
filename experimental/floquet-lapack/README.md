# NEXT-EXT-32B — optional high-dimensional Floquet spectrum

This opt-in C++17 LAPACKE backend accepts a checked reduced monodromy matrix
(1–128 coordinates). It does not alter the dependency-free native trajectory
header, default library build, production integrator, orbit closure or event
semantics. Use `native_floquet_lapack(map)` after `native_period_map`.

Scale the matrix, compute left/right eigenvectors and real/complex multipliers
with DGEEV, reconstruct conjugate pairs, and independently check both residuals
against the original scaled matrix. Report spectral radius, infinity norm,
per-mode residuals and reciprocal left/right eigenvalue conditioning.
The induced-norm stable result is a sufficient mathematical bound in exact
arithmetic (with a numerical margin in this implementation); other spectral
verdicts are explicitly estimates. The ambiguity band is a screening heuristic,
not a rigorous enclosure. Poor conditioning, near-unit radius, unsupported
dimensions, nonfinite inputs and failed eigenpair checks cannot produce a
definitive spectral stability claim. No clinical or continuous-time stability
claim; this is the spectrum of a discrete fixed-phase map.

```sh
sudo apt-get install liblapacke-dev libyaml-cpp-dev libjsoncpp-dev
cmake -S experimental/floquet-lapack -B build-floquet -DCMAKE_BUILD_TYPE=Release
cmake --build build-floquet --target test_floquet_lapack test_native_floquet --parallel 2
ctest --test-dir build-floquet -R '^test_(floquet_lapack|native_floquet)$' --output-on-failure -V
```

For standalone spectral tests use `-DEON_FLOQUET_NATIVE_TEST=OFF`.
Optional variables `EON_LAPACKE_INCLUDE_DIR`, `EON_LAPACKE_LIBRARY`,
and `EON_LAPACKE_EXTRA_LIBRARIES` allow a compatible installed backend.
Linux native CI required; Windows LAPACKE provisioning remains unqualified.

Local strict GCC 14.2 C++17 standalone test linked against installed OpenBLAS
LAPACKE. Analytic nonnormal stable rho 0.6, rotated complex-pair unstable rho
1.2, max normalized left/right residual 5.493809190654519e-16,
defective-mode minimum reciprocal condition 2.442490654175345e-24.
The defective and neutral cases must remain inconclusive.
Source blob IDs: header 951912c91fe5adffa6ce81c8b56427584bdb1580;
standalone test 0998e206e73aa368b7094e417b3213b2ea228e15.
Native 3-storage RC chain test has an independent analytic product of BE
amplification factors on three nonuniform steps; native build/CI pending.
No archived literature simulations rerun.
