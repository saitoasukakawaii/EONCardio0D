# DOYLE-04G6F-D: paired phase-operator performance benchmark

Optional benchmark only; no default build changes, CTest registration or
automatic workflow. Requires the shared trajectory cache from #120 and
does not depend on the optional EONOpt optimizers.

Compare two legitimate Gauss-Newton paths for the same two-phase network,
same four scaled parameters, identical weighted observations and the same
direction sequence:

- explicit: construct one shared primal cache, assemble weighted Jacobian
  rows in batches of sixteen objectives on that cache, then compute
  J^T(Jd)+penalty*d directly from those stored rows.
- matrix_free: construct the same shared primal cache, then apply Jd and
  J^T w without assembling the observation Jacobian.

Neither path forms a normal matrix. Both paths use one qualified cached
primal orbit. The explicit comparator is not artificially penalized with
a fresh primal solve per observation. An explicit forward-column or
optimized dense/BLAS comparator is not included; conclusions are limited
to these actual implementations. Repeated synthetic rows are not
independent physiological information. The weight normalization prevents
the test objective from growing simply because row count increases.

## Build and use

    cmake -S experimental/phase-operator-benchmark -B build-phase-operator-benchmark -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-operator-benchmark --config Release --target phase-operator-benchmark

Use the built executable (append .exe and Release/ as appropriate on
Windows). Start with a small numerical smoke case:

    python experimental/phase-operator-benchmark/run_benchmark.py build-phase-operator-benchmark/phase-operator-benchmark --rows 100 --actions 4 --replicates 1

For the full bounded campaign:

    python experimental/phase-operator-benchmark/run_benchmark.py build-phase-operator-benchmark/phase-operator-benchmark --rows 100 256 1024 4096 --actions 20 --replicates 3 > operator_benchmark.json

The driver uses separate fresh processes for each implementation, both BE
and trapezoidal, alternating execution order for repeated pairs. Every
warm-up and timed action vector must agree within a scale-aware numerical
tolerance. Failure produces no successful report. It records the exact
binary SHA-256, host OS/architecture, per-replicate times and medians.
Run on an otherwise idle host and preserve compiler/build flags and source
revisions with the report. No absolute timing threshold is used in CI.

Timing separates common cache construction, explicit row assembly and
repeated actions, excluding the warm-up and JSON output. The total ratio
is for the declared number of actions, not an optimization speedup claim.
The per-process peak RSS is Linux ru_maxrss converted from KiB, or Windows
PeakWorkingSetSize in bytes. This includes runtime, cache, temporary
workspace and result vectors; it is not an isolated heap allocation
measurement or directly comparable across operating systems. Unsupported
platforms report null. Explicit Jacobian payload is only rows*parameters*
sizeof(double); it excludes row-container overhead and other buffers.
The matrix-free observation Jacobian payload is zero, not total memory.

This fixture exercises 100-4096 rows and four parameters; it is a
controlled operator microbenchmark, not a complete 4096-row inverse,
64-parameter scaling result or clinical qualification. Benchmark source
and driver must be built and executed before reporting measured speed or
memory results. No historical literature simulation is required.
