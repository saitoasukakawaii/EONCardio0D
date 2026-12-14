# Literature refresh: archive unresolved scopes, expand open-source benchmarks

The archive is a scope-level administrative disposition, not a physics verdict. It preserves all old passing and failing evidence in place and references the immutable main baseline. No existing criterion is relaxed. The metadata audit reads the historical registry only. Existing verified examples remain eligible and historical strict audit still fails where it failed previously. Reopening requires new primary evidence or demonstrated implementation error. Do not automatically schedule archived heavy runs.

## Naghavi et al. 2024

DOI 10.1016/j.artmed.2024.102995, Appendix Table 2 and methods. Author source MIT, pinned in sources.json. The author numerical solver offers exact max and a smoothed valve. This initial protocol uses only exact max (no leakage), fixed 75 bpm and the baseline five-volume closed loop. Use the raw Pa/ms values from BaselineCase.py, not rounded table or ModularCirc adaptation. Units: 133.322 Pa/mmHg, 1000 ms/s. Native mixed pressure is a Ees (V-V0) + (1-a) A expm1(B(V-V0)); a is cosine until transition, followed by exponential relaxation. Native RK4 uses the actual volume tangent in its local stability screen. This law is RK4-only, excludes diaphragm attachments, and has no GUI validation.

Fixed first and fifteenth beats, 1 ms sample interval, native steps 0.1 and 0.05 ms versus independent Pa/ms DOP853. Predeclared limits: maximum absolute errors 0.03 mL, 0.03 mmHg, 0.5 mL/s, inventory drift 1e-7 mL. Both resolutions must pass. Preserve raw output and receipt even if a criterion fails. No source author executable, PINN, parameter inversion, animal data or clinical acceptance is claimed here. Status remains pending until observed CI results.

Next sources are screened, not accepted: CABG 2024 Appendix C, ECLIPSE 2025 (repository access unresolved), ModularCirc software fixtures. Do not substitute surrogate parameters for missing inputs.
