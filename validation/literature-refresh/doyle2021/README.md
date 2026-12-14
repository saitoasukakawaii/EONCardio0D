# Doyle 2021 source-exact phase-switch benchmark

DOI [10.1093/imammb/dqab012](https://doi.org/10.1093/imammb/dqab012), Table 1, Table 2, equations (2.1)–(2.9), (2.15)–(2.20). Full source reviewed from a privately supplied PDF, SHA256 aa6f4018100cc1dcd58f3215de3fc4a46f0806b2e2cc0f102f097b9ed905b3df; PDF not redistributed.

Three distinct cases: biventricular, healthy Fontan, failing Fontan. Volumes L, time min, pressure mmHg, flows L/min. Total volume 5 L, systolic/diastolic proportions 30/70%, periods 1/1/0.78 s. Keep the original negative systolic reference volumes; physical state is continuous at switching and pressures jump. Phase-gated valves are not pressure diodes. Fontan Rv and Rpa are in series; reconstruct intermediate Ppa from flow. For closed valves, reconstruct the disconnected vessel-side pressure from the adjacent zero-flow resistor. We derive from the unreduced balance laws, not the potentially inconsistent affine sign in printed reduced systolic equation (2.21).

No initial conditions published in Table 1; arbitrary explicitly recorded positive-volume starts used for washout, not fitted. The first trial of equal-pressure initialization was rejected by C++ because its transient chamber volume went negative; final fixed starts are declared in both drivers. Paper discards 100 cycles; fixed point on the 5-L invariant subspace independently compared to DOP853 after washout and standalone C++17 RK4 at 1000 and 2000 steps per phase. Sample both one-sided pressure limits at the phase boundary (2002 rows). CO from exact net ejection per period rather than the original unspecified quadrature; arterial mean as printed, pulmonary pressures time-weighted. Do not use a smooth activation or alter parameters to force a match.

Local run before submission: 26/27 rounded Table 2 metrics within 5%; biventricular 11/11; healthy 8/8; failing 7/8. Failing Pp = 11.16961 mmHg versus printed 13 mmHg (14.08% miss); Fig. 3(c) appears closer to 10–12 mmHg. No formal erratum established. Max six-run C++/matrix absolute discrepancies: volume 2.997e-13 L, pressure 1.214e-10 mmHg, flow 4.321e-11 L/min. C++ comparison concerns the standalone benchmark driver, not production Network or the clinical model. NumPy 2.3.5, SciPy 1.17.0, Python 3.13.5; rerun with CI environment recorded. Preserve both numerical pass and paper miss; no historical statuses overwritten. Tables 3–8 sensitivity replication and general production/GUI integration remain pending.

Run in this directory:
```sh
g++ -std=c++17 -O2 -Wall -Wextra -Werror native.cpp -o native
python doyle2021.py
for c in biv healthy failing; do
  ./native "$c" 1000 > "$c-native.csv"
  ./native "$c" 2000 > "$c-fine.csv"
done
python verify.py
```
