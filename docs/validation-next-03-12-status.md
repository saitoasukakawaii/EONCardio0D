# NEXT-03–12 continuation acceptance snapshot

Baseline 01d285332ca03dda19558f3aeb7b230e3ce13f57. Merged PRs 5, 6, 7. Actual CI and dependency receipts: validation-next-03-12-receipts.json. Frozen Varanis and Sharma results plus hash-based reuse in validation/continuation/receipts.

| Task | Current state | Remaining |
|---|---|---|
| 03 | Coupled KS leaflet BE events with event localization, contact reset, transport and conservation; tested Linux/Windows | full historical KS 2006a/b source-exact waveform and certified hidden event detection |
| 04 | Positive- and zero-Amin implicit valve paths; signed momentum, exact zero-area endpoint, Fig.4/5 replay | moving-control-volume physics, full pericardial coupling, severe paper mismatch |
| 05 | Three new initial-condition challenges; independent DOP853 and inventory passed | original printed resistance/reference and paper targets remain mismatched |
| 06 | Frozen pathology S1/S2/S3 at 40k/80k steps; 5/9 original 5% screens, three previously used for pathology selection | exact pathological parameter source and full waveform; no independent pathology acceptance |
| 07 | Liang normal 0/8, Fontan 7/8; Kung public source reconstructed: 12/12 numerical cases and 120/120 Table 3 scalars | generic YAML migration for Kung, Doyle source parameters and original Liang mismatch |
| 08 | Pulsatile six-compartment loop with four causal delayed effectors | exact Ursino/Heldt reflex parameters, independent published transient validation |
| 09 | Signed inertial synthetic pump with speed head, volume ledger, independent BE | device-specific head data and VAD paper validation |
| 10 | Opt-in coupled hybrid BE complementarity/event solver | nonsmooth BDF2, coupled heart mechanics, full generalization |
| 11 | Frozen calibrated transfer and full-rank synthetic pump fit with held-out points | independent published inverse problem and uncertainty |
| 12 | Dual-platform target tests and independent Windows control/viewer bundle | integration into production GUI/portable release |

No legacy production source, input or historical physical thresholds were modified. This snapshot intentionally records partial completion, not full validation closure. CI artifact retention is bounded; source receipts record producing SHA and numerical summaries. Kung PR 8 and zero-area PR 10 are now merged following actual checks; see the supplemental receipt below.


## Supplemental verified results

Merged code head 4efe2f5548174491294c841a5bca4f977d4766c2. PR [#8](https://github.com/saitoasukakawaii/EONCardio0D/pull/8) and [#10](https://github.com/saitoasukakawaii/EONCardio0D/pull/10) are merged. See [machine-readable source-scoped receipts](validation-next-kung-zero-area-receipts.json).

- **Kung 2014 (NEXT-07), verified for standalone author-source Table 3 reproduction only:** 12 cases, original 12 s/20 us protocol, 33 output channels × 12000 samples per case. Exact author parameters from pinned CC BY 4.0 archive. Fortran repairs are defined initialization only. Full original table checked visually in PDF p.6. All 120 metrics within 5%; maximum relative error 0.7521395%. Max stressed-volume drift 3.638e-11 mL. Original A/B waveforms remain archived; the full table score is postprocessing only. Not clinical validation or generic YAML integration. CI [A/B archive reuse + Table 3](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49110101473).
- **Mynard 2012 (NEXT-04/10), partial:** zero area handled without artificial minimum leakage; original positive-area momentum retained. Coupled synthetic inventory drift 2.274e-13 mL. Normal/mild/severe Fig.4 normalized area errors 0.541823%, 0.661030%, 23.051396%; severe remains failed. Fig.5 mild/severe zeta MAE 0.0046192/0.0091201; both pass original 0.05 threshold. Prescribed pressure reference, no paper flow acceptance. Dual-platform [zero area CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49110179107), [hybrid regression CI](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49110179108). Liang full replay reused using 28 dependency hashes, no unnecessary recomputation.
- The original historical inventory and strict physics criteria are unchanged. This supplemental status supersedes older open-task descriptions for the verified scopes only. Remaining KS diaphragm/pericardial coupling, source-exact feedback/VAD/Doyle reproduction, Sharma pathology discrepancies and nonsmooth higher-order integrators are open.
