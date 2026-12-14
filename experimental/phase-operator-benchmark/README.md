# DOYLE-04G6F-D: three-way phase-operator performance benchmark

Optional benchmark only; no default build changes, CTest registration or
automatic workflow. Requires the shared trajectory cache from #120 and
does not depend on the optional EONOpt optimizers.

Compare three Gauss-Newton implementations at identical model, observation,
coordinate and direction settings within each scenario:

- explicit_adjoint: assemble weighted Jacobian rows from one cached primal
  orbit in batches of sixteen reverse objectives.
- explicit_forward: assemble weighted Jacobian columns by applying the
  cached directional operator to each coordinate basis vector. This is
  an essential comparator when the number of observations exceeds the
  number of parameters.
- matrix_free: use Jd and J^T w directly on the same cached primal orbit
  without assembling the observation Jacobian.

Both explicit paths use the same stored-row J^T(Jd)+penalty*d routine.
None forms a normal matrix. No explicit path is artificially penalized
by a fresh primal solve per row or column. A tuned BLAS implementation is
not included, so the comparison is specific to these implementations.
Repeated synthetic rows are not independent physiological information.
Weights are normalized by row count.

The 4- and 15-parameter cases use the same three-node, two-phase network;
the latter includes all global resistance and phase-local compliance and
reference-volume coordinates. The 64-parameter case uses a separate
13-node connected ring with two scheduled phases and 64 disjoint
coordinates. Observations sample the available nodes, branches, phases and
times. Changing from 15 to 64 also changes state dimension, so it is not
an isolated parameter-count experiment. These are synthetic benchmarks,
not physiological calibration models.

## Build and use

    cmake -S experimental/phase-operator-benchmark -B build-phase-operator-benchmark -DCMAKE_BUILD_TYPE=Release
    cmake --build build-phase-operator-benchmark --config Release --target phase-operator-benchmark

Use the built executable (append .exe and Release/ as appropriate on
Windows). Start with a numerical smoke case:

    python experimental/phase-operator-benchmark/run_benchmark.py build-phase-operator-benchmark/phase-operator-benchmark --rows 100 --actions 4 --replicates 1

Default-size campaign (four parameters):

    python experimental/phase-operator-benchmark/run_benchmark.py build-phase-operator-benchmark/phase-operator-benchmark --rows 100 256 1024 4096 --actions 20 --replicates 3 > operator_benchmark.json

Optional parameter and state-dimension campaign; this is deliberately
not the default, because repeated 4096-row adjoint assembly can be costly:

    python experimental/phase-operator-benchmark/run_benchmark.py build-phase-operator-benchmark/phase-operator-benchmark --rows 100 1024 4096 --parameters 4 15 64 --actions 20 --replicates 3 --timeout 900 > operator_scaling.json

The driver runs each mode in a fresh process for BE and trapezoidal,
rotating the order across replicates. Every pair of warm-up and timed
action vectors must agree within a scale-aware numerical tolerance;
repeat runs must also agree. Failure produces no successful report.
Schema 2 reports exact binary SHA-256, host OS/architecture, dimensions,
per-replicate times and medians. Preserve source revisions and compiler
flags alongside the output; use an otherwise idle host.

## Driver-only regression

    python -B -m unittest discover -s experimental/phase-operator-benchmark -p test_driver.py -v

The six standard-library regressions cover all supported dimensions,
malformed and inconsistent receipts, third-path numerical disagreement,
rotation order, missing memory metrics and cost-crossing calculation.
They use synthetic receipts, not a C++ solver or actual measurements.

## Interpretation

Timing separates cache construction, explicit row/column assembly and
repeated action cost, excluding warm-up and JSON output. The total
cost ratio refers to the declared number of actions at one fixed point,
not end-to-end optimization speedup. The driver also reports a simple
linear fixed-plus-per-action cost crossing estimate, where positive and
finite, with both cost components. This is an estimate, not a measured
crossover or a guarantee for another action count.

Per-process peak RSS is Linux ru_maxrss converted from KiB, or Windows
PeakWorkingSetSize in bytes. It includes runtime, cache, temporary
workspace and result vectors, not an isolated heap allocation, and
cannot be compared directly across operating systems. Unsupported
platforms report null. The explicit Jacobian payload is only
rows*parameters*sizeof(double), excluding row-container overhead and
other buffers. Matrix-free Jacobian payload is zero, not total memory.

The campaign covers up to 4096 observations and 64 coordinates. It is a
fixed-point operator microbenchmark, not a full 4096-row inverse or a
clinical qualification. There is no absolute timing gate, and no
measured speed or memory result until the source is built and executed.
No historical literature simulation is required.
