# NEXT-03–12 continuation acceptance snapshot

Baseline 01d285332ca03dda19558f3aeb7b230e3ce13f57. Merged PRs 5, 6, 7. Actual CI and dependency receipts: validation-next-03-12-receipts.json. Frozen Varanis and Sharma results plus hash-based reuse in validation/continuation/receipts.

| Task | Current state | Remaining |
|---|---|---|
| 03 | Coupled KS leaflet BE events with event localization, contact reset, transport and conservation; tested Linux/Windows | full historical KS 2006a/b source-exact waveform and certified hidden event detection |
| 04 | Positive-Amin Mynard coupled opening/flow law and analytic test | zero-Amin contact, moving-control-volume physics, full pericardial coupling, severe paper mismatch |
| 05 | Three new initial-condition challenges; independent DOP853 and inventory passed | original printed resistance/reference and paper targets remain mismatched |
| 06 | Frozen pathology S1/S2/S3 at 40k/80k steps; 5/9 original 5% screens, three previously used for pathology selection | exact pathological parameter source and full waveform; no independent pathology acceptance |
| 07 | Liang new BE solver original normal 0/8, Fontan 7/8, exact old-backend numerical agreement; official Kung archive pinned and reviewed | Kung source-exact reproduction PR 8 separate, Doyle source parameters and original Liang mismatch |
| 08 | Pulsatile six-compartment loop with four causal delayed effectors | exact Ursino/Heldt reflex parameters, independent published transient validation |
| 09 | Signed inertial synthetic pump with speed head, volume ledger, independent BE | device-specific head data and VAD paper validation |
| 10 | Opt-in coupled hybrid BE complementarity/event solver | nonsmooth BDF2, zero-area valve, coupled heart mechanics, full generalization |
| 11 | Frozen calibrated transfer and full-rank synthetic pump fit with held-out points | independent published inverse problem and uncertainty |
| 12 | Dual-platform target tests and independent Windows control/viewer bundle | integration into production GUI/portable release |

No legacy production source, input or historical physical thresholds were modified. This snapshot intentionally records partial completion, not full validation closure. CI artifact retention is bounded; source receipts record producing SHA and numerical summaries. Kung PR 8 must be independently tested before merge.
