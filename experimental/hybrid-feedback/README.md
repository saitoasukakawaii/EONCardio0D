# NEXT-EXT-04/05/06: hybrid resistance feedback and held-pressure ports

An experimental C++17 network composes the existing globally implicit hybrid residual with a sampled delayed resistance effector. Fixed heart rate; other effector kinds are not implemented in this backend. Each controller tick performs a consistent algebraic/rate remap, holding all differential states exactly, including ventricular/vascular volumes, inertial flow, leaflet angle/velocity and the external ledger. For coronary .in/.mid/.out the owning T18–T19 resistance and the expanded branch coefficient are changed together. Zero-Amin area valves are rejected until their parameter-remap policy is qualified.

The integration uses event-aware BE, not the adaptive named-feedback trapezoidal method. The optional held-pressure coupling API uses the existing EONCardioCoupling SI convention (Pa, m³ positive inward). Deep clones retain delayed command queues, controller clock, contact modes and cumulative transport; every complete port/advance trial is transactional. No linear ramp, checkpoint serialization, or native nonlinear EONCardio1D full-network validation is claimed. An optional Model adapter targets the independently versioned EONCardioCoupling API, with a pinned coupled linear acoustic tube test. Its base Model rejects unsupported pressure ramps and checkpointing.

Build: cmake -S experimental/hybrid-feedback -B build-hybrid-feedback
cmake --build build-hybrid-feedback --config Release --target test_hybrid_feedback
ctest --test-dir build-hybrid-feedback -C Release -R hybrid_feedback_port --output-on-failure -V

Tests: coupled dynamic leaflet with live R feedback, coronary mid-layer resistance control with independent T19 residual, exact delayed response and incidence, SI port sign and clone/rollback. These are synthetic engineering tests, not literature or patient validation.

Optional integration: clone EONCardioCoupling at `0a01e1a7c8cad56e9360a4c028d95939e3bd432e`, configure with `-DEON_COUPLING_SOURCE_DIR=/path/to/EONCardioCoupling`, build `test_hybrid_coupled_tube` and run `ctest -R hybrid_coupled_tube`. The coupling library owns the pressure/flux nonlinear solve; the adapter returns integrated native flux, not pointwise endpoint flow.

## NEXT-EXT-10: fixed-HR multi-effector extension

The source-compatible resistance constructor remains. The explicit `with_effectors` factory accepts resistance multipliers, absolute passive-storage V0 (mL), and active-elastance multipliers for independent, nonwrapping cosine chambers. V0 is applied at a controller tick through a differential-state-preserving DAE remap. Active elastance is latched only at relaxed phase zero; when a beat coincides with a controller tick the preceding command is latched first. A pressure-continuity audit and actual latch event record are emitted. The clone retains pending control history, applied values and beat counter. No negative V0, duplicate targets, coronary internal storage, diaphragm-owned storage, viscous/nonlinear storage or active-pressure targets are admitted for these two new effectors. Fixed HR, event-aware BE and the existing zero-area restriction remain. Native tests compare independent delay laws, pressure laws, incidence and clone behavior. The unified CLI/GUI report command and applied values in correct units. No clinical or literature acceptance is added.
