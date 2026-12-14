# Frost mixed-cosine dependency impact review

Reviewed branch head: `29f6acb980e718a13ef3148210e5ad7d4ebcb164`.
Aligned main baseline: `27e6399fe29f3cf36cbfac3e1bd311aebe4ab609`.

## Source scope

Compared the complete Git trees against the common parent `d606bc2e7302d13900e484903b957b2f27e6afc9`. The ten changed paths have no content conflict with main. No historical registry, input, acceptance threshold or evidence blob is changed. The four production source changes are confined to the new appended enum value, opt-in YAML parser, RK4 constructor/pairing guards, cosine rise/fall activation dispatch and mixed pressure-law dispatch. The CMake change adds an excluded-from-all benchmark target. The existing cosine_exp and linear activation paths are retained. These observations are a source review, not a new acceptance of all historical model families.

## Existing exact-head evidence

- [Native full-loop benchmark](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49212020417): success.
- [Hybrid](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49212020158), [DAE](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49212020128), [Naghavi](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49212020227): success.
- [Targeted diagnostics](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49212020198): Linux and Windows C++ diagnostics/transient tests and same-binary diagnostics on/off invariance passed; archive check failed for seven exact changed dependency paths. Downstream tests skipped. Windows package passed. The separate historical strict audit exited 2 for unresolved paper discrepancies. Those failures are retained, not waived or reclassified.

## Added compatibility gate

The exact-hash profile records the reviewed dependency changes without modifying the frozen registry. A new Linux job compiles both the pinned prior source and the candidate under the same environment, then compares three new two-beat synthetic cases (linear cosine BE and RK4, cosine_exp RK4) for exact summary, exit and waveform equality with finite samples and inventory drift <= 1e-7 mL. No archived expensive replay. New job and all affected diagnostics are pending CI. Do not merge on profile match alone: inspect the new compatibility receipt, fresh targeted jobs, and original strict historical status. No paper waveform or clinical qualification is claimed.
