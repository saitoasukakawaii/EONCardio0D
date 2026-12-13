# NEXT-03–12 continuation acceptance snapshot

Baseline 01d285332ca03dda19558f3aeb7b230e3ce13f57. Merged PRs 5, 6, 7. Actual CI and dependency receipts: validation-next-03-12-receipts.json. Frozen Varanis and Sharma results plus hash-based reuse in validation/continuation/receipts.

| Task | Current state | Remaining |
|---|---|---|
| 03 | Coupled KS leaflet and KG displacement/velocity residuals, opposite swept-volume transport, dual-platform tests | original KS 2006a/b full paper waveform and periodic acceptance; certified hidden event detection |
| 04 | Positive/zero-Amin valve, pericardial and septal coupling T5–T8, signed pressure-dependent beds T16, 14-beat reduced 0D replay | coronary layers, moving-control-volume physics, severe area mismatch, original distributed circulation |
| 05 | Three new initial-condition challenges; independent DOP853 and inventory passed | original printed resistance/reference and paper targets remain mismatched |
| 06 | Frozen pathology S1/S2/S3 at 40k/80k steps; 5/9 original 5% screens, three previously used for pathology selection | exact pathological parameter source and full waveform; no independent pathology acceptance |
| 07 | Liang normal 0/8, Fontan 7/8; Kung public source reconstructed: 12/12 numerical cases and 120/120 Table 3 scalars | generic YAML migration for Kung, Doyle source parameters and original Liang mismatch |
| 08 | Pulsatile six-compartment loop with four causal delayed effectors | exact Ursino/Heldt reflex parameters, independent published transient validation |
| 09 | Signed inertial synthetic pump with speed head, volume ledger, independent BE | device-specific head data and VAD paper validation |
| 10 | Opt-in coupled hybrid BE solver with KG and Mynard cardiac mechanics | nonsmooth BDF2, adaptive LTE, coronary layers, full generalization |
| 11 | Frozen calibrated transfer and full-rank synthetic pump fit with held-out points | independent published inverse problem and uncertainty |
| 12 | Dual-platform target tests and independent Windows control/viewer bundle | integration into production GUI/portable release |

No legacy production source, input or historical physical thresholds were modified. This snapshot intentionally records partial completion, not full validation closure. CI artifact retention is bounded; source receipts record producing SHA and numerical summaries. Kung PR 8 and zero-area PR 10 are now merged following actual checks; see the supplemental receipt below.


## Supplemental verified results

Merged code head 4efe2f5548174491294c841a5bca4f977d4766c2. PR [#8](https://github.com/saitoasukakawaii/EONCardio0D/pull/8) and [#10](https://github.com/saitoasukakawaii/EONCardio0D/pull/10) are merged. See [machine-readable source-scoped receipts](validation-next-kung-zero-area-receipts.json).

- **Kung 2014 (NEXT-07), verified for standalone author-source Table 3 reproduction only:** 12 cases, original 12 s/20 us protocol, 33 output channels × 12000 samples per case. Exact author parameters from pinned CC BY 4.0 archive. Fortran repairs are defined initialization only. Full original table checked visually in PDF p.6. All 120 metrics within 5%; maximum relative error 0.7521395%. Max stressed-volume drift 3.638e-11 mL. Original A/B waveforms remain archived; the full table score is postprocessing only. Not clinical validation or generic YAML integration. CI [A/B archive reuse + Table 3](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49110101473).
- **Mynard 2012 (NEXT-04/10), partial:** zero area handled without artificial minimum leakage; original positive-area momentum retained. Coupled synthetic inventory drift 2.274e-13 mL. Normal/mild/severe Fig.4 normalized area errors 0.541823%, 0.661030%, 23.051396%; severe remains failed. Fig.5 mild/severe zeta MAE 0.0046192/0.0091201; both pass original 0.05 threshold. Prescribed pressure reference, no paper flow acceptance. Dual-platform [zero area CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49110179107), [hybrid regression CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49110179108). Liang full replay reused using 28 dependency hashes, no unnecessary recomputation.
- The original historical inventory and strict physics criteria are unchanged. This supplemental status supersedes older open-task descriptions for the verified scopes only. Remaining KS diaphragm/pericardial coupling, source-exact feedback/VAD/Doyle reproduction, Sharma pathology discrepancies and nonsmooth higher-order integrators are open.

## Implicit cardiac mechanics (PR #12)

Merged code 88c02e586bd4ef3732fc80483271a9d8faff7abb, exact producing head da4d7c3a810e14abe983283eadecf99def522b9f. Six engineering jobs passed. [New CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49111132162), [hybrid regression](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49111132047), [zero-area regression](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49111132050), [four full raw fixed-window calculations](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49111132162/artifacts/16674583059). See [machine-readable receipt](validation-next-cardiac-mechanics-receipts.json).

- KG analytic position error 9.194e-15 m, independent four-chamber pressure elimination error 3.553e-14 mmHg. New coupled original KS 11-beat 10k/20k steps; force residual <=2.85e-14 N; fine 1/6 peak screen (MV +4.988%), nonperiodic beat error 1.0. Left KG min -4.9993 mm vs -29.1 mm; LV peak 85.7592 vs 102.7 mmHg. This is NOT source paper acceptance. No change to pressure-force sign, input coefficients, or thresholds.
- New coupled Mynard 2015 reduced 0D load: fixed beat 14 both 10k/20k steps, periodic threshold 1e-4 met. Independent pressure reconstruction error <=2.004e-12 mmHg, mass drift <=2.32e-11 mL, max local balance <=5.69e-14 mL. Fine CO 6.21160486 L/min vs table 6.2; mean SA 87.90727 vs 97, PA 13.26517 vs 15 mmHg. This is a 0D load approximation, not original distributed circulation validation. Coronary remains explicitly unsupported by hybrid.
- Complete Liang revalidation was required by the shared header change and passed numerical agreement. Refresh exact dependency receipts for reuse; no repeated calculations for docs-only changes.

## Guarded high-order time integration (PR #14)

[PR #14](https://github.com/saitoasukakawaii/EONCardio0D/pull/14), merged aa0e04e9733c1d7449d27da7714ef7b771ef09e8. All eight final CI jobs passed, Linux setup-only HTTP 403 retried successfully. [Time CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49112268718), [five new raw calculations](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49112268718/artifacts/16675587180). Variable-step BDF2 in smooth regions, restart on identified active changes/activation knots, exact multistep transport, BE/BDF2 local defect comparison and rejected-trial rollback. Zero-area Mynard remains BE, no certified detection of hidden events or rigorous BDF2 LTE. RC analytic order ratio 4.02693; variable-grid recurrence error 4.44e-16 mL; coupled leaflet eight events and 1968 BDF2 intervals; drift 1.42e-13 mL. Fixed-grid Liang original 0/8 and 7/8 (both periodic); KS original fixed 11 beats remains nonperiodic (174 events). No original physics criteria changed. Detailed [fixed evidence](../experimental/hybrid-time/fixed_receipt.json). Historical BE runs reused by exact reviewed friend-only declaration normalization.
