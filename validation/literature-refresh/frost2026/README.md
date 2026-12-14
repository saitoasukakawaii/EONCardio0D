# LIT-REFRESH-04 — Frost et al. (2026), RLC component
Paper: [Frost et al., Rapid personalisation of cardiovascular models using invasively measured right ventricular pressure](https://doi.org/10.1016/j.compbiomed.2026.111811). The authors' pipeline uses the ModularCirc KorakianitisMixedModel and publishes synthetic fixtures. The exact pipeline and inspected component revisions, source parameter path and acceptance protocol are in source.json.

The four source-derived arterial R, C and L sets are frozen. Each test isolates one upstream compliance and the next downstream compliance, joined by the source RL branch. Synthetic initial pressures 30 and 25 mmHg, zero flow, zero reference volumes, no other branches. These conditions are **not** a paper clinical case. No parameters are fitted.

Reference: with d = p1-p2, solve d' = -(1/C1+1/C2)q and q'=(d-Rq)/L by the independent matrix exponential. Recover pressures using conserved C1*p1+C2*p2. Check both native RK4 resolutions at 101 samples, signed cumulative transport, inventory and non-increasing stored hydraulic energy. Reference does not call EON. All raw output and receipts are preserved by CI even on failure. This is a pure 0D component engineering test, not a validation of published RV pressure, full circulation, inverse model or clinical use.

Local independent preflight: matrix exponential vs DOP853 maximum pressure-difference error 7.26e-12 mmHg and flow error 3.64e-10 mL/s over four cases. A separately implemented matrix RK4 preflight at 10 us and 5 us had maximum pressure-difference error 1.31e-10 and flow error 4.51e-9. Native EON compilation/execution remains pending CI. These are not native receipts.

Run:
```sh
cmake -S validation/literature-refresh/frost2026 -B build-frost -DCMAKE_BUILD_TYPE=Release
cmake --build build-frost --config Release --target frost_rlc
python -m pip install numpy scipy
python validation/literature-refresh/frost2026/verify.py --build build-frost --out results/frost-rlc
```

Next: identify the paper-era ModularCirc revision and source units/activation functions; pin the author synthetic fixture row, exact solver initialization and observed pressure traces before full-loop comparison. Do not redistribute the upstream pipeline or raw datasets without confirming rights. No 1D/3D model, no historical validation rerun, no modification to previous strict thresholds.
