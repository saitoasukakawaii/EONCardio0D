# VALIDATION-NEXT continuation — experimental DAE and valve events

PRs [#1](https://github.com/saitoasukakawaii/EONCardio0D/pull/1), [#2](https://github.com/saitoasukakawaii/EONCardio0D/pull/2), and [#3](https://github.com/saitoasukakawaii/EONCardio0D/pull/3) are merged. The code snapshot covered here is 3385a294165664c99f1f8f775eda544981fb12f8. Historical strict literature acceptance still fails with exit 2; thresholds and previous source inputs remain intact.

The additive machine-readable receipt [validation-next-continuation.json](validation-next-continuation.json) contains actual stdout reports from all four passing Linux/Windows jobs and pinned Git blob hashes verified against the merged tree. It supplements the earlier task ledger in validation/next/tasks.json; paper classifications are unchanged. Raw output artifacts retain their original expiration policies.

- **NEXT-10**: separate `eon-cardio0d-dae` CLI, compatible legacy YAML/JSON bridge, BE comparison and 4001-sample independent BDF2/Radau comparison. All nine channels passed; max pressure error 0.00064304 mmHg, volume 0.00117227 mL, flow 0.02434195 mL/s, and volume ledger 1.71e-12 mL. Inertial valves, dynamic leaflets, coupled heart/coronary laws, GUI and adaptive LTE control remain unsupported by this bridge.
- **NEXT-03**: prescribed-gradient unilateral contact, inelastic angular speed reset, release event, signed transport. All eight events matched the independently transcribed hybrid DOP853 reference. Max angle error 1.762e-11 rad, event time difference 9.537e-11 s in this synthetic fixture, max forward/reverse integral error 0.000143 mL. Endpoint scanning does not prove arbitrary hidden events cannot occur. No coupled circulation validation claimed.
- **NEXT-12**: both modules passed Linux and Windows engineering CI. No new packaged GUI/portable release of these opt-in executables. The legacy default solver is unchanged.

Re-use: compare the pinned dependencies and any changed toolchain or input protocol before replay. The archived strict literature failure is not a required engineering success and must not be converted into a paper pass.

- [DAE integration CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49105397238)
- [Valve contact CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49105576507)
- [Historical strict failure](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49096056044)
