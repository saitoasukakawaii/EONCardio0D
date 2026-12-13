# Unified transient session API (NEXT-08/10/12)

Opt-in C++17 session abstraction and standalone CLI `eon-transient`. No
legacy CLI, GUI, kernel or historical physical criterion changed. Two explicit
backends: arbitrary supported EON network via existing HybridTimeIntegrator
(guarded BDF2/BE, adaptive defect control), and fixed topology CVSim-21 via the
verified continuous EventVolumeModel (adaptive trapezoid and feedback).
CVSim remains a named physiological model, NOT an arbitrary-graph reflex
controller. No automatic assignment of regional feedback gains.

Both implement topology (node and oriented branch IDs), channels with units,
sample and advance, cumulative signed branch transport, cardiac/leaflet event
records, inventory/external exchange and balance residual. Absolute time
includes t=0; no periodic convergence requirement or last-beat-only output.
Result format: waveform.csv, events.csv, summary.json. Completion metadata
published only after success; output directory must be new. A failed run may
leave diagnostic CSVs but has no completed summary. Nonfinite values and
unknown envelope/controls are rejected. Input YAML/JSON is local, bounded
to one MiB; no external file references. The CVSim template includes the
153 numerical defaults and 21 initial pressures from archived official
C initialization at pin 8ae91dd5e2626c3a08075fc719db1045a596757c; CI
checks exact parsed doubles against prior hashed input tables. This is a
self-contained numerical profile, not third-party source code. Tilt protocol
is a project engineering case, not patient data.

Build (install root EON deps first):
```sh
cmake -S experimental/transient-api -B build-transient -DCMAKE_BUILD_TYPE=Release
cmake --build build-transient --config Release --target eon-transient
./build-transient/eon-transient experimental/transient-api/cases/rc.yaml --out rc-result
./build-transient/eon-transient experimental/transient-api/cases/cvsim21.json --out tilt-result
```
On Windows use Release/eon-transient.exe. `--duration 1` runs a short prefix;
duration must be an integer multiple of the output sample interval. CVSim
control frequency is separate and power-of-two, output frequency divides it.
The full 70 s example matches the previously validated policy; tests only
execute 1 s prefix and RC analytic fixture, compare archived native samples.
Do not claim GUI integration or arbitrary-topology dynamic HR in Hybrid.
Existing source-discrete strict tilt FAILED stays unchanged.

The C++ session rejects invalid time requests before advancement, and becomes explicitly faulted if an internal integration fails after partial progress. A faulted session cannot expose a stale transport snapshot, statistics, events, or resume; discard it. Expanded YAML depth/node count and duplicate keys are checked before conversion. Tests cover an actual accepted subinterval followed by an exhausted attempt budget, invalid times, nested duplicates and recursive aliases.
