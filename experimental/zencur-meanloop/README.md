# LIT-REFRESH — signed mean-flow model and ZenCur refill (experimental)

The original four synthetic fixtures below cover equation verification. The [separate Zenker study](../../validation/literature-refresh/zenker2007/) uses the audited Text S1 inputs to check the deterministic response and compare 279 readings from the original figures. Neither study validates clinical outcomes or ZenCur animal data.

The [Curcio 2020 reconstruction](../../validation/literature-refresh/curcio2020/) adds the published Table 3 inputs and checks the curves, 439 plotted markers and the feedback envelope. The independent pressure-coordinate calculation exposed an initial transient in group 4 that a whole-minute comparison missed.

**Calibrated cases.** The original `Model` accepts the same two `Parameters` values. `TunedModel` uses a validated `Coefficients` object. `curcio::prepare(inputs)` converts L, minutes and mmHg to mL, seconds and mmHg, sets the initial CVP reference, and returns the model and state. The venous endpoints are values at unit and zero drive respectively. A literal perturbation in the paper study reverses them in one case. The drive can reach zero with a zero minimum heart rate. Both end-volume derivatives then vanish without evaluating a reciprocal frequency.

**Local accuracy.** Include `step_control.hpp` for `controlled_rk4(model, x, seconds, flow_ml_s, stats)`. The user of this API supplies one constant external flow and aligns all discontinuities. One step and two half steps are compared across all seven states, both pressures, rate and flows. Default absolute limits are 0.0001 mL, 0.0001 mmHg, 0.0001 beats/min, 0.0001 mL/s and 0.000001 for drive. A ratio above one triggers recursive bisection, up to 12 levels by default. Accepted values come from the two half steps. Model domain errors and exhausted depth raise exceptions. `AccuracyStats` counts attempted checks, including rejected ones. This option costs at least three RK4 evaluations per requested interval and estimates a local discrepancy. The fixed-grid `rk4` call remains available for reproducing the original studies.

Sources:
- Zenker, Rubin and Clermont (2007), DOI 10.1371/journal.pcbi.0030204, Eqs. 4–24, Table 2, Fig. 9.
- 2019 published erratum DOI 10.1371/journal.pcbi.1007155 changes the sign of k3 in the filling solution.
- Curcio et al. (2020), DOI 10.1155/2020/7936895, Eqs. 11–12, 46–49: https://pmc.ncbi.nlm.nih.gov/articles/PMC7781723/.

**Arterial sign.** Zenker's printed Eqs. 20 and 24 use dVa/dt = Ic - Ico while the definitions describe Ic as artery-to-vein flow and Ico as vein-to-artery flow. In the pump-off two-compliance limit, the literal sign amplifies the pressure difference. The [Text S1 supplement](https://doi.org/10.1371/journal.pcbi.0030204.sd001) confirms dVa/dt = Ico - Ic on line 76 of the ODE function, consistent with Curcio Eqs. 11 and 46. The published 2019 correction addresses k3 alone. See the [source audit](source-audit.json).

**Direct equilibrium.** Include `equilibrium.hpp` and call `equilibrium(model, total_ml)` without refill. When `model.feedback` is false, pass an optional third argument for the fixed effector (default 0.5). This solves the zero-input equilibrium and checks all derivatives. See the [derivation and low-volume limit](../../validation/literature-refresh/zenker2007/README.md). `Parameters::table` remains the default for existing callers. `Parameters::text_s1` selects supplement inputs.

**Resistance perturbations.** The positive `resistance_scale` multiplies both resistance endpoints. The default is 1. The [Figure 7 study](../../validation/literature-refresh/zenker2007/resistance/) exercises very small multipliers. RK4 subdivides for the local vascular decay time. During those splits with constant input and zero refill the two half steps are checked against their joint volume balance before reconstructing venous volume. Excess local drift raises an error. The reported pair defect precedes reconstruction.

The new kernel uses Zenker Table 2 values in mmHg, mL and seconds and the explicit Curcio signed volume law; optional refill follows Eq.49 (signed, no clipping). It has five mean-flow states ES, ED, Va, Vv and sympathetic drive S; two additional integral ledger states track external and refill volume. ES/ED are beat-characteristic variables, not physical reservoirs added to Va+Vv. This is not an intrabeat pressure or PV-loop simulator.

Four 300 s synthetic fixtures: 5 L baseline; 4.5 L and 0.8 contractility scaling; fixed withdrawal 5 mL/s from t=100 to 150 s; same withdrawal with refill coefficient 1.5 mL/(s mmHg), enabled at 100 s with independently determined reference CVP. Initial ES/ED 20/40 mL and S=0.5 are prescribed numerical inputs, not author experimental values. Reference data are independently computed DOP853 states, not measured trajectories or author output. C++ RK4 aligns both input discontinuities exactly. Every 1 s, compare 13 columns across both resolutions (0.05 and 0.025 s). Per-channel limits are frozen in verify.py. Check inventory and external/refill ledger to 1e-8 mL. The raw signed refill is not a treatment model or clinical prediction. No validation beyond specified parameter ranges and fixtures is implied.

Run:
```sh
c++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror experimental/zencur-meanloop/replay.cpp -o /tmp/meanloop
/tmp/meanloop 20 > /tmp/coarse.csv
/tmp/meanloop 40 > /tmp/fine.csv
python experimental/zencur-meanloop/verify.py /tmp/coarse.csv /tmp/fine.csv /tmp/zencur
```

The local receipt retains the historical raw output digests. After introducing the additional parameter set, both resolutions of the synthetic fixtures remained byte-identical on the same local toolchain. Independent raw observations and subject-specific inputs are still needed to assess ZenCur animal data.
