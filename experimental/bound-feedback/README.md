# Named physiological feedback (NEXT-08/11)

Opt-in C++ named binding layer on the existing residual-network subset.
Bindings explicitly identify sensor pressure node, effector kind and target,
setpoint, sensor-filter time constant, gain, response time constant, delay
and bounds. Baselines are nominal HR, resistance scale 1, active elastance
scale 1 and the target passive compartment's V0. Each binding has its own
causal delayed first-order state; no borrowed CVSim region gains.

Physical-time controller ticks are independent of BE step subdivision.
The low-pass sensor uses the previous pressure held over the completed
sampling interval; new targets are registered only at the current tick.
HR advances continuous phase, nominal cosine shape is time warped (not a
new rate-specific activation formula), and active elastance commands latch
at a fully relaxed phase-zero boundary before simultaneous controller
updates. Resistance and V0 changes trigger a consistent-initialization
solve that holds every differential coordinate, including inertial flow and
external ledger, fixed. No mass correction or resetting volumes.

Scope: linear passive or nonoverlapping cosine storage, prescribed pressure,
junction, ordinary R/RL and static diode branches supported by the existing
DAE adapter. Nonlinear/viscous storage, pactive, Liang/Hill/Mynard activation,
diaphragms, coronary laws and dynamic/inertial valves explicitly rejected.
Fixed maximum-step BE in rate coordinates, no adaptive LTE or BDF2 claim.
The named backend is exposed through eon-transient as bound_feedback_be; GUI binding editing and portable packaging remain separate. A partial advance failure
poisons the session. Input fixture is synthetic, not clinical validation.

Build: cmake -S experimental/bound-feedback -B build-bound
cmake --build build-bound --config Release --target feedback-replay test_bound_feedback
Run: build-bound/feedback-replay experimental/bound-feedback/closed.yaml NEW_OUT 0.0005
The unit test uses analytic constant sensor delayed R/V0 response, invalid
bindings and remapping checks. A separate independent six-volume DOP853
closed-loop reference computes live feedback and phase without using
native waveforms as forcing; two BE resolutions, original output timestamps
and independent cumulative incidence audit. No old CVSim/Fontan/KS case
recalculated.

## NEXT-EXT-03: opt-in adaptive trapezoid

`Integration::adaptive_trapezoid` solves the same index-1 network in endpoint rate coordinates; it compares one full step with two half steps and accepts only the conservative pair. Known controller, beat and cosine activation boundaries truncate trials. No rejected trial changes feedback state or cumulative flow. The absolute tolerance is in channel-native units; the relative term scales each channel. Smooth second-order behavior is expected, but hidden static-diode crossings are not certified and no higher-order dynamic valve/coronary claim is made. BE remains the default. CLI backend: `bound_feedback_trapezoid`.
