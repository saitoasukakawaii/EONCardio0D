# DOYLE-QUAL-DYN-06I · Observation design under synthetic noise

This experiment uses the [06H](PERTURBATION.md) minimax, Euclidean
and two profile points. No additional patient observations or
published targets are involved. Keep the historical 26/27 result.

## Design

At 5 L use PAs, PAd, mean Ppa, mean Pp, SVl and LVEDV. Omit the two
algebraically redundant summaries PAmean and COl. Candidate additions
are LVEDP, pulmonary venous inflow at opening (Qpv_open), pulmonary
storage pressure at opening and end of diastole (Pp_open, Pp_end),
systemic venous pressure at opening (Pv_open), diastolic duration in
seconds and LV pressure just after opening (LV_open). Opening is on
the diastolic side of the phase switch. Pressures use mmHg, flows
L/min and volumes L.

Compute derivatives of log predictions with respect to the seven
source-relative shifts. This weights observations equally for independent,
equal-variance log noise. Check centered differences at two step sizes
against an independent mL/s trapezoidal orbit and its numerical derivatives.
Compare all seven singles and 21 pairs using the smallest singular value
in the worst of four local designs. Scores with rank below seven use zero.
At full numerical rank the recorded linearized standard deviations are
0.01 times the row norms of the pseudoinverse. They ignore bounds,
model error and nonlinearities. A singular value barely above the 1e-7
cutoff does not imply useful precision.

The highest single score is LVEDP (0.09534), closely followed by LV_open
(0.09524). LVEDP plus Pp_end leads pairs (0.10456). These rankings only
cover the chosen candidates and reference points.

## Bounded refits

Generate synthetic truth using the independent trapezoidal integrator
at the 06H minimax point. Reuse 20 standard normal vectors (seed 6109)
across designs and both noise scales. Fit the exponential-map model
to each perturbed log vector with SLSQP from two starts and retain
the smaller residual. Record both-start separation, bias, per-parameter
RMS error and the number of fits approaching a bound within 1e-6.
The six-summary fit is underdetermined and its output depends on
optimizer choices. In the table each entry is 100 times the RMS of
the seven shift errors across all 20 draws, followed by bound hits.

| Extra signals | Log SD 0.005 | Log SD 0.02 |
|---|---:|---:|
| None | 4.13% (9) | 7.14% (17) |
| Qpv_open | 3.89% (9) | 7.35% (18) |
| LVEDP | 1.83% (9) | 5.75% (17) |
| LVEDP + Pp_end | 1.97% (8) | 6.00% (16) |

The local worst-direction score and finite-sample RMS measure different
properties. The second signal did not reduce RMS in this small experiment.
Frequent bound hits limit interpretation, especially at higher noise.
No claim of statistical significance, practical measurement accuracy,
clinical utility or globally optimal sensor selection follows.

## Reproduce

Use NumPy 2.3.5 and SciPy 1.17.0. Reuse the 06H receipt from the same
workflow. The output contains its SHA-256, coordinates, local scores,
noise draws, selected fits and start gaps.

    python design_checks.py
    OPENBLAS_NUM_THREADS=1 python design.py perturbation.json > design.json
