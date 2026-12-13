# NEXT-EXT-04/05/06: hybrid resistance feedback and held-pressure ports

An experimental C++17 network composes the existing globally implicit hybrid residual with a sampled delayed resistance effector. Fixed heart rate; other effector kinds are not implemented in this backend. Each controller tick performs a consistent algebraic/rate remap, holding all differential states exactly, including ventricular/vascular volumes, inertial flow, leaflet angle/velocity and the external ledger. For coronary .in/.mid/.out the owning T18–T19 resistance and the expanded branch coefficient are changed together. Zero-Amin area valves are rejected until their parameter-remap policy is qualified.

The integration uses event-aware BE, not the adaptive named-feedback trapezoidal method. The optional held-pressure coupling API uses the existing EONCardioCoupling SI convention (Pa, m³ positive inward). Deep clones retain delayed command queues, controller clock, contact modes and cumulative transport; every complete port/advance trial is transactional. No linear ramp, checkpoint serialization, native coupling Model subclass, or 1D full-network validation is claimed.

Build: cmake -S experimental/hybrid-feedback -B build-hybrid-feedback
cmake --build build-hybrid-feedback --config Release --target test_hybrid_feedback
ctest --test-dir build-hybrid-feedback -C Release -R hybrid_feedback_port --output-on-failure -V

Tests: coupled dynamic leaflet with live R feedback, coronary mid-layer resistance control with independent T19 residual, exact delayed response and incidence, SI port sign and clone/rollback. These are synthetic engineering tests, not literature or patient validation.
