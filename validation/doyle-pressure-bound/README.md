# DOYLE-QUAL-DYN-06D · Failing Fontan inventory bound

[06C](../doyle-failing-inverse/) tested a pressure calibration. This check
asks whether **any** periodic forward orbit in that parameter family could
match three Table 2 targets within 5%. It uses the [source transcription](../literature-refresh/doyle2021/doyle2021.py)
and [archived targets](../../docs/literature-refresh/doyle2021-receipt.json)
for DOI 10.1093/imammb/dqab012. Run `python bound.py` and
`python -m unittest -v` here with Python 3. No simulation is required.

## Necessary condition

Use L, min, mmHg. Let P denote cycle mean Pp, E denote LVEDV, S denote
SVl, T = 0.013, Q = S/T, d = 0.7 and s = 0.3. Keep the phase gates,
5 L inventory, vascular reference volumes, vascular compliances, diastolic
LV law, Rpv and R = Rv + Rpa fixed as in the failing case. Allow any
systolic compliance and Rc ≥ 19.53, since 21.7 exp(−0.1) ≥ 21.7 × 0.9.
Require nonnegative Qa, Qvpa and Qpv. All means use the full cycle or
the specified phase, with normalized time weights.

1. Periodicity makes every branch transport S. The two continuously
   open resistors give mean Pv = P + R Q and mean Pa = P + (R + Rc) Q.
   Pa here is arterial storage pressure, distinct from Table 2 PAmean.
2. On any forward interval of at most one cycle, pulmonary volume can
   rise by at most S since total inflow is S and outflow is nonnegative.
   Thus systolic mean Pp exceeds diastolic mean Pp by at most S/Cp.
   Diastolic mean Pp is at least P − s S/Cp.
3. Qpv flows only in diastole. Its diastolic mean is Q/d, so mean
   diastolic LV volume is at least Cd (P − s S/Cp − Rpv Q/d).
   During systole the LV only ejects and retains at least E − S.
4. Add the three mean vascular volumes and the weighted LV bounds.
   After subtracting 4.107 L of vascular reference volumes this gives

       0.893 ≥ (Ca + Cv + Cp + d Cd) P + s E + B Q
       B = (Ca + Cv) R + Ca × 19.53 − Cd (Rpv + d s T/Cp) − s T
         = 0.065420875 min > 0.

All coefficients are positive. Substituting E ≥ 0.95 × 0.188 and
S ≥ 0.95 × 0.0378 yields **P ≤ 12.180241 mmHg** (rounded up).
Requiring P ≥ 12.35 would require at least 5009.18058625 mL.
The common relative tolerance must therefore be at least 5.9667%.
This is a necessary lower bound. Feasibility at 6% remains unknown.

The argument also applies to exact periodic full-grid theta balances
with nonnegative flows and consistent convex quadrature on each phase.
Sparse diagnostic samples need not satisfy the identity. Changing Cp,
R, the period, gates, inventory or allowing reverse flow requires a
new analysis. This does not identify a publication error, change the
historical 26/27 result or establish clinical validity.

[06E joint inventory envelope](JOINT.md) varies Cp, series resistance
and inventory while also enforcing COl and Ppa summary bands.

[06F continuous filling constraint](DYNAMICS.md) derives an inventory-independent
Pp ceiling and checks the 24 remaining cell/slice pairs with periodic dynamics.

[06G filling-law sensitivity](FILLING.md) compares changes in Rpv, Cd
and phase duration with and without recalibrating vascular and systolic parameters.

[06H minimum changes and identifiability](PERTURBATION.md) compares
two perturbation objectives at 5 L and profiles the Rpv/Cd ambiguity.

[06I observation design](DESIGN.md) compares seven signals and their
pairs, with bounded refits on matched synthetic data.

[06J regularized inversion](REGULARIZATION.md) compares two shrinkage scales,
bound hits and interval coverage under matched synthetic noise.
