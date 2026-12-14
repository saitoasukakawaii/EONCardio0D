# Pfaller et al. 2021: RCR asymptotic convergence (equation-level)

Source: [On the Periodicity of Cardiovascular Fluid Dynamics Simulations](https://doi.org/10.1007/s10439-021-02796-x), Annals of Biomedical Engineering 49, 3574–3592. [Open manuscript](https://arxiv.org/abs/2102.00107). Section 2.4, equations (13)–(15) of the published article.

This is a controlled **pure 0D equation-level** qualification, not a reconstruction of the original 52-model population, patient parameters, or 1D/3D initialization. Parameters are selected here and explicitly identified as synthetic. No original patient measurements are claimed.

For fixed Q, zero outlet pressure, and tau = Rd*C:
```
Pc(t) = Rd*Q + (Pc0 - Rd*Q)*exp(-t/tau)
Pin(t) = Pc(t) + Rp*Q
Pc_n = Rd*Q + (Pc0 - Rd*Q)*(1+h/tau)^(-n)
```
Units: mmHg, mL, s. Q=5 mL/s, Rp=0.2, Rd=2 mmHg s/mL, Pc0=2 mmHg, T=1 s. Choose tau/T=0.5, 3, 6. Each uses 100, 200, and 400 backward-Euler steps per cycle. The step response is deliberately not periodic at 2 cycles. Compare native pressure, both signed flows, storage volume, volume balance, exact discrete solution, continuum first-order refinement, and nonzero asymptotic endpoint error. Compare only last-beat samples (absolute t=1+phase_s).

```sh
cmake -S . -B build-pfaller -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build build-pfaller --config Release --target eon-cardio0d --parallel 2
python -B validation/literature-refresh/pfaller2021-rcr/verify.py build-pfaller/eon-cardio0d --out pfaller-evidence
```
On Windows use the actual Release executable path. Output directory must not exist. Inputs, native CSV/JSON, stdout/stderr and independently computed metrics are retained. Numerical acceptance awaits actual native runs; no prior historical cases are rerun by this test.
