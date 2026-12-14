# LIT-REFRESH-05 — source-derived full closed-loop 0D model
Frost et al. (2026), DOI [10.1016/j.compbiomed.2026.111811](https://doi.org/10.1016/j.compbiomed.2026.111811), use ModularCirc for the forward model. This protocol expands the isolated arterial component scope to a ten-storage, four-inertial-state, four-valve closed loop, using the current publicly inspected MIT ModularCirc default parameter object rather than claiming the paper's exact dependency revision or cohort.

- Pipeline source inspected: [5f6d812bab6fdc01b097f392258e02b088dafb3e](https://github.com/alan-turing-institute/cvd-net-pipeline/tree/5f6d812bab6fdc01b097f392258e02b088dafb3e), `src/cvdnet_pipeline/simulate_data.py`. No pipeline data/code redistributed.
- ModularCirc source: [2d9799e2533bbc2e7cc2a1afd6aa842dd563a867](https://github.com/alan-turing-institute/ModularCirc/tree/2d9799e2533bbc2e7cc2a1afd6aa842dd563a867), `Models/KorakianitisMixedModel.py`, `Models/KorakianitisMixedModel_parameters.py`, `Components/HC_mixed_elastance.py`, `HelperRoutines.py` under src/ModularCirc. Units mmHg, mL, s; zero relative regurgitant area.
- New native RK4-only mixed_cosine chamber: P=Pext + a Ees (V-V0)+(1-a) A expm1(B(V-V0)). Ventricular rise/fall match source activation 2. Atrial delay +0.08 s corresponds to onset 0.92 s and symmetric 0.045 s rise/fall, matching source activation 3 at T=1 s. Existing cosine_exp and linear laws unchanged.
- Deliberately use a synthetic positive 800 mL initial volume distribution and four inertial flows of 80 mL/s. The source software defaults include 450 mL in a 0.08 mL/mmHg compliance and empty compartments. Independent LSODA preflight starting from that default volume and zero inertial flows produced negative volumes; do not silently clip, infer author flow initialization, or claim a reproduction of the published test means. The new initial condition is a numerical fixture, not a fit or a patient.
- Fixed two beats, 1001 time points and 30 output channels. Independent direct ODE Radau and LSODA, native RK4 10 and 5 microseconds. Prespecified absolute limits 0.002 mL, 0.002 mmHg, 0.05 mL/s, 1e-7 mL inventory. Both grids and reference crosscheck must pass. No claim of periodic convergence, clinical performance, the original paper's Bayesian inversion or upstream software test mean reproduction.
- Local standalone algebraic RK4 preflight (not linked to EON) versus Radau: coarse max errors 7.77e-6 mL, 2.66e-5 mmHg, 0.00143 mL/s; fine 8.98e-6 mL, 6.51e-5 mmHg, 0.00465 mL/s. LSODA vs Radau independently preflighted. Native CI must independently compile and run before acceptance.
- Next: pin paper-era dependency, exact author parameter row and initial flow semantics, reproduce a released synthetic waveform with its beat/time indexing and immutable tolerances. No archived historical heavy reruns.

Run:
```sh
cmake -S . -B build-frost -DCMAKE_BUILD_TYPE=Release
cmake --build build-frost --target eon-frost-loop --config Release
python validation/literature-refresh/frost-loop/verify.py --exe build-frost/eon-frost-loop --out results/frost-loop
```
For Visual Studio use build-frost/Release/eon-frost-loop.exe. CI uploads raw traces and receipts even on failure.
