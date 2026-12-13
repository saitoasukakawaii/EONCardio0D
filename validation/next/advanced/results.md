# Advanced diagnostic results and residual network assembly

## Actual evidence

- [Run 49095645202](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49095645202), job 151021924320. Machine-readable `literature_receipt.json` retains both complete stdout diagnostic JSON objects, the exact producing commit, pinned file Git blob hashes, and the time-limited raw artifact link.
- [Raw outputs](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49095645202/artifacts/16668082833) include unchanged-source native inventory cases, generated experiment inputs, full final-cycle CSVs, solver stdout/stderr and the isolated KS source variant. The original baseline cases were not rerun for the diagnostic.
- Liang: ten normal inventory trials; selected 1948.6328125 mL by CI only (3.2994269 vs target 3.3), 7/8 screened scalars. LA maximum volume remains -7.53%. Reallocating added volume to the lower venous compartment changes CI by <2e-6 L/min/m2. Frozen same-inventory Fontan transfer 0/8, so the same-inventory hypothesis is not closed. Original Fontan 1650 mL is preserved.
- KS: re-read user-supplied original PDF p.619 Eqs.10–12, p.623 Table 3. Positive displacement is into the atrium; the printed force and volume correction signs agree with the existing implementation. Table 3's acceleration-like coefficient units are not unambiguously compatible with the displayed force equation and elastance units; do not assume an erratum. Force reversal in an isolated variant produced one of six peak limits for original input, three of six for fitted input, with fitted minimum displacement -49.66 mm. Both failed periodic convergence at fixed beat 11. This tests a hypothesis, not the paper's exact implementation or a correction. Legacy remains unchanged.
- `reuse_literature.py` compares actual checked-out bytes to pinned dependencies before avoiding duplicate diagnostic runs. It refuses stale evidence. A stale dependency triggers fresh calculation, not an acceptance promotion.

## Experimental network

`include/eoncardio0d/experimental/residual_network.hpp` provides named DOF registration and global residual/analytic Jacobian assembly for storage nodes, prescribed pressures, algebraic junctions, linear/time-varying and exponential storage, viscous pressure law, R/L/K links, a static ideal diode and prescribed pressure head with R/K pump losses. The pressure head may vary with physical time. This is not a specific rotary or displacement device model.

An additional differential coordinate integrates net external blood exchange within the same BE/BDF2 residual. The identity total V minus integrated supply is thus audited in the same discrete scheme, rather than approximated afterward by endpoint quadrature. Source functions must be deterministic; no state-dependent feedback adapter, YAML, GUI, dynamic leaflet, complementarity with inertia, or hybrid-event solver is provided yet.

Tests independently reconstruct RCR plus a zero-storage junction, the analytic steady pump curve, a variable-elastance viscous compartment driven by a signed-source protocol, the exponential storage law and the static diode. They check analytic versus finite-difference Jacobian, signed flow and mass ledger. Prior solver/feedback component tests passed on Linux and Windows at 8ba41c0. New assembly tests require the next CI result before claiming success.
