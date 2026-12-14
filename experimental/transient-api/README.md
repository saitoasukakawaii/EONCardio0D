# Unified transient session API (NEXT-08/10/12)

Opt-in C++17 session abstraction and standalone CLI `eon-transient`. No
legacy CLI, GUI, kernel or historical physical criterion changed. Three explicit
backends: arbitrary supported EON network via existing HybridTimeIntegrator
(guarded BDF2/BE, adaptive defect control), and fixed topology CVSim-21 via the
verified continuous EventVolumeModel (adaptive trapezoid and feedback).
The separate `bound_feedback_be` backend uses the verified named pressure sensor/effector layer and fixed maximum-step BE, not adaptive BDF2. CVSim remains a named physiological model, NOT an arbitrary-graph reflex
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
Do not claim GUI integration or arbitrary-topology dynamic HR in Hybrid. The bound feedback backend has a restricted linear passive/cosine DAE subset.
Existing source-discrete strict tilt FAILED stays unchanged.

The C++ session rejects invalid time requests before advancement, and becomes explicitly faulted if an internal integration fails after partial progress. A faulted session cannot expose a stale transport snapshot, statistics, events, or resume; discard it. Expanded YAML depth/node count and duplicate keys are checked before conversion. Tests cover an actual accepted subinterval followed by an exhausted attempt budget, invalid times, nested duplicates and recursive aliases.

## Named feedback backend
Use schema_version 1, backend `bound_feedback_be`, a standard EON network
under model.network and the explicit binding sequence under model.bindings.
Controls: control_dt, max_dt, optional attempt_budget. Output includes
HR_signal, cardiac_phase, beat_count, control_tick_count, and each named
feedback sensor (filtered/observed in mmHg), command/applied (bpm, 1 or mL
according to effector kind). Phase-reset events are actual accepted backend
timestamps, not inferred from sampled waveforms. The controller updates at
its own cadence; the reported response is held between control ticks.
No new physiological or published waveform acceptance is implied.
Run the short analytic example `cases/bound_feedback.yaml`; existing
accepted long trajectories are not recomputed for this interface check.

The opt-in `bound_feedback_trapezoid` backend uses the same named bindings and channels with guarded adaptive trapezoid step doubling (`control_dt`, `max_dt`, `min_dt`, `relative`, `absolute`, `attempt_budget`). The two conservative half steps count as accepted steps; rejected trials are reported separately. The controller itself remains fixed-cadence and causal. The BE backend is unchanged; GUI selection and packaging integration are separate. This is not a certified hidden-event detector or a higher-order claim for dynamic valves.

## Fixed-HR periodic mode (NEXT-EXT-07)

Use `backend: hybrid_bdf` with a `periodic` mapping instead of `duration_s` and `sample_hz`: `samples_per_cycle`, `max_cycles`, optional `min_cycles`, `stable_cycles`, `relative`, `absolute`. The same session advances on an exact phase grid; compare whole sampled physical waveforms, incremental transport and sampled discrete modes. Require a consecutive streak; output `completed_periodic` and explicit `converged` (false at max cycles without acceptance). Absolute time and all raw waveform samples remain available; no phase alignment. Feedback/CVSim, time-dependent coupling boundaries and GUI periodic mode remain unsupported; no hidden event or rigorous fixed point certificate.

## Hybrid feedback (EXT-04/05/10 integration)

Select `backend: hybrid_feedback_be` for the implicit hybrid network with sampled feedback. The input network and bindings use the same envelope as the named feedback backend. Accepted kinds: `resistance_scale`, `unstressed_volume` (independent linear passive storage), and `elastance_scale` (independent nonwrapping cosine chambers, latched at relaxed phase zero). Controls: `control_dt`, `max_dt`, optional `root_tol` and `attempt_budget`. Leaflet/contact and coronary residuals remain in the hybrid hydraulic solve; controller updates remain sampled and conservative. Variable HR is now opt-in using `heart_rate` for an independent nonwrapping cosine/passive network only; unsupported storage effectors and periodic feedback convergence remain intentionally unsupported. The nominal HR in the model is unchanged. Output includes live HR, continuous within-beat phase, completed beat count, bpm-valued command/applied and actual phase-reset events. No new activation formula is fitted.

Outputs: native pressure/volume/flow, coronary and leaflet coordinates, cumulative branch transport, observed and filtered pressure, applied and commanded actuator values, fixed HR, controller tick count, genuine leaflet/latch events and mass ledger. Commands and applied values coincide for R/V0 but may differ for latched elastance; phase-reset events are emitted only for the variable-rate clock. The workbench exposes this backend explicitly and refuses incompatible bindings without silently deleting them. Windows packaging uses the same executable. This is an engineering interface, not a new literature acceptance claim.

Zero-area valve remapping is admitted in `hybrid_feedback_be` (EXT-11) through a distinct zero-duration consistency graph with exact accepted q/z history preservation. No direct feedback actuator changes valve geometry. Time-discrete zero-area dynamics remain the existing endpoint method; this does not establish higher-order valve accuracy.

Use `hybrid_feedback_bdf` for the optional guarded BDF2/BE feedback backend (same bindings and supported physics). Additional controls `min_dt`, `relative`, `absolute_factor`; `absolute_factor` uses the existing HybridTimeIntegrator channel scales, not the absolute tolerance of the named trapezoid backend. Output channels `integration_be_steps`, `integration_bdf2_steps`, `integration_restarts`, `integration_zero_area_be_steps`, `integration_rejected`, `integration_max_defect` provide actual scheme/rejection counts. History is restarted at every control, phase and output boundary. Zero-area valve networks remain BE-only; there is no global second-order or clinical-validation claim.

## NEXT-EXT-15: fixed-HR feedback periodic orbits

`periodic` is now supported by `hybrid_feedback_be` and `hybrid_feedback_bdf` for fixed-HR networks with constant prescribed pressure boundaries. The nominal period must contain an integer number of controller ticks, and `samples_per_cycle` must be a multiple of that number. No variable-rate orbit claim. Compare phase-matched hydraulic and effector channels, phase-relative cumulative transport, discrete modes, event kind/subject/time, and the entire delayed controller history (including held target and pending activation times relative to the sample). Exclude monotonically increasing work/cycle counters and raw phase rounding. The convergence streak cannot start before both compared cycles have live rather than initial delay prehistory. Output reports `feedback_history_match`, `feedback_scaled_error`, and `events_match`; bounded nonconvergence is explicit. The method is a sampled numerical criterion, not a proof of an attracting orbit; GUI periodic mode and external time-varying/coupled boundaries remain out of scope. The per-cycle memory and total sample/time budgets are bounded.

## NEXT-EXT-17: event-phase variable-HR periodic return

For `hybrid_feedback_be` or `hybrid_feedback_bdf` with a `heart_rate` binding, explicitly set `periodic.event_phase: true`. Each output sample is an actual accepted phase crossing; the physical timestamp is computed from the current held rate and recomputed after every controller update. Phase one records the genuine beat reset, hence the output phase is zero there. `samples_per_cycle` need not be commensurate with the controller interval; every intermediate control tick is separately captured for convergence (not added to the CSV). Compare actual RR periods, phase-grid elapsed times, controller tick counts and phases, delayed queue activation times relative to the sample, full feedback history, physical channels, transport increments and event schedules. The time tolerance is `absolute + relative * max(RR_current, RR_previous)` seconds. Clock/queue mismatches and prehistory block acceptance. Output includes `event_phase`, `clock_match`, `clock_scaled_error`, `controller_ticks_match`, `controller_ticks_per_cycle`, `beat_period_s`, `period_change_s`. The worst-case horizon uses the admitted lower HR bound, and total phase/tick samples are capped. Fixed-HR periodic behavior is unchanged without opt-in. Noncommensurate controller clocks and multi-beat/quasiperiodic orbits are not mislabeled as one-beat periodic convergence. This is a numerical return test, not a proof of an orbit or its stability; no variable-rate coupled-heart/coronary support, automatic multi-beat search, or GUI periodic mode is claimed.

## NEXT-EXT-19: bounded multi-beat return detection

For variable-HR event-phase mode, optionally set `periodic.max_orbit_beats` (1 default, 2–16 opt-in). Compare each beat to each retained lag using the complete event-phase comparison, including controller clock, relative delayed queues, physical states, events and signed transport. For lag k, require k × stable_cycles consecutive passing beat comparisons, i.e. complete repeated blocks rather than isolated recurrence. The smallest currently qualified lag is returned; this is sampled recurrence, not a proof of mathematically minimal period, bifurcation, or stability. `cycles` remains the number of actual completed beats, `stable_cycles` counts completed passing return blocks, `orbit_beats`, `orbit_period_s`, `orbit_controller_ticks`, and `orbit_match_streaks` describe the qualified return (zero orbit fields if none). Fixed-rate mode retains its original behavior and rejects multi-lag requests. Total retained frames are bounded. Tests include 75 bpm with 125 ms controller cadence (5 beats = 4 s = 32 ticks), refusal with maximum lag 4, and selection of lag 1 when it qualifies. No claim of physiological period doubling from clock recurrence alone.
