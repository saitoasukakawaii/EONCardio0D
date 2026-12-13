# NEXT-EXT-06 native nonlinear 0D/1D coupling qualification

This new short synthetic case connects the implicit HybridFeedbackNetwork (sampled delayed resistance feedback) to the actual nonlinear finite-volume EONCardio1D kernel via EONCardioCoupling. It does not repeat the historical legacy 0D/native 1D closed-loop or periodic qualification. The native source versions and accepted-state overlay are pinned in CI. Static gauge pressure Pa, integrated inward volumes m³, two matched interfaces and closed total volume. The audit reconstructs domain and junction balances from raw volume/exchange CSV, independent of the production balance counters.

Scope is held-pressure coupling, a single artery, fixed HR, resistance feedback and an 80 ms window. No full cardiac-cycle, network anatomy, waveform accuracy or patient-validation claim. The original EONCardioCoupling convergence thresholds and previous validated results are untouched.
