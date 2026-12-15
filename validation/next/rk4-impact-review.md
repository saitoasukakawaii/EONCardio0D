# Impact review for constrained 0D RK4 and native logging

The comparison baseline is 750c9727e4357c7713e7b1f9cd8caaf794aa9368. The accompanying dependency profile fixes the exact source blobs. The archived study registry, replay inputs, historical thresholds and strict paper acceptance workflow are unchanged.

## Paths affected

- The constructor admits ordinary viscous chambers, static resistive junctions and inertial unilateral valves on RK4. Prescribed pressure, special chamber laws and junction connectivity retain their storage constraints. Mynard chambers use their separate coupled pressure law.
- In the absence of newly admitted components, the RK4 right hand side still evaluates the same chamber, coronary, link and diaphragm laws in the original order. For constrained stages the new residual evaluation repeats those laws, including the Mynard pressure solve. The old backward Euler residual and linear solve are unchanged.
- The 0D CLI optionally uses header-only spdlog. A GUI request enables tagged diagnostics on the separate diagnostic stream. The summary and waveform writers are unchanged. The coupled CLI uses the existing pinned upstream kernels, with a separate standalone tree invocation.
- The two new RK4 paths need separate verification. Previously archived paper results do not qualify them. Valve switching can reduce the observed integration order.

## Targeted checks

Compiled baseline and candidate with GCC 14, C++17, -O1 -DNDEBUG and the same yaml-cpp and JsonCpp libraries. For each of the built-in ks_full, mynard, liang_biv and sharma models, used an isolated copy with min_cycles set to 2 and the CLI override --cycles 2, preserving step counts, methods and all model parameters. With tagged logs enabled for the candidate, all four pairs of JSON and CSV files matched byte for byte. These short comparisons check unchanged paths, not periodic convergence.

The unit suite checks a viscous storage element discharging through a resistive junction against an independent integral, a unilateral inertial valve against exponential decay up to closure, and the sign of subsequent flow. A separate exploratory run with liang_biv switched to RK4 reached the configured beat tolerance after 32 beats at 800, 1600 and 3200 steps per cycle. The last-beat aortic valve flow integrals from Mean_Q_AV at those resolutions were 72.847690, 72.846888 and 72.846886 mL. This refinement comparison has no paper acceptance threshold.

The [preceding candidate diagnostics](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49460141188) reported changed source hashes and retained the historical strict failure. This review accounts for source changes only. No historical failure has been reclassified.
