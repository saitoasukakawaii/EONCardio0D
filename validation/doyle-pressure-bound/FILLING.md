# DOYLE-QUAL-DYN-06G · Changes to the filling law

The [06F bound](DYNAMICS.md) assumes the original filling law. Here we
deliberately change it. A fitted point inside the eight summary bands
does not requalify the Table 1 parameterization. The archived forward
result remains 26/27.

## Design

At 5000 and 5050 mL, vary one or all of Rpv, Cd and the diastolic time
fraction d within ±20% **relative** to 1.2 mmHg min/L, 0.028 L/mmHg
and 0.7. The resulting d interval is [0.56, 0.84] with period fixed
at 0.78 s. The range is an exploratory stress test. For each inventory
compare fixed remaining parameters with conditional recalibration in
the 06F box (log Rc and log Cls shifts ±0.1, Cp and Rv+Rpa scales
0.9–1.1 at fixed split). The 5050 mL slice also changes inventory.

Use two SLSQP starts per case to minimize the largest absolute relative
error over PAs, PAd, PAmean, Ppa, Pp, COl, SVl and LVEDV. Preserve the
source reporting convention PAmean = 0.3 PAs + 0.7 PAd even for changed
gating. It is a derived target, not a time integral. Every metric is
used in fitting. There is no holdout or statistical inference.

## Best observed maximum errors (%)

| Changed | 5000 fixed | 5000 recalibrated | 5050 fixed | 5050 recalibrated |
|---|---:|---:|---:|---:|
| Rpv | 10.236 | 5.604 | 4.667 | 3.624 |
| Cd | 8.431 | 3.888 | 4.663 | 3.484 |
| d | 9.705 | 4.880 | 5.024 | 3.686 |
| All three | 6.816 | 3.255 | 4.611 | 3.451 |

At 5000 mL one modified-model example uses Cd = 0.0224, original Rpv
and d, log Rc shift −0.01504857, log Cls shift 0.03276254 and both
vascular scales 0.9. Several bounds are active. These searches do not
establish unique parameter estimates, minimum necessary changes, or
infeasibility where the best observed error exceeds 5%.

## Checks and reproduction

Run the following here with NumPy 2.3.5 and SciPy 1.17.0.

    OPENBLAS_NUM_THREADS=1 python filling.py > filling.json

Each row records both start scores, the selected parameters and the
eight values. Phase matrix exponentials are checked with explicit-flow
DOP853 including the filling identity at the actual Rpv, Cd and d.
The separate mL/s checker independently assembles a four-node incidence
matrix, solves periodic closure and inventory by least squares, and
integrates with 1000 trapezoidal steps per phase. It checks sampled
flow signs, volumes, both sides of each switch, closure, eight summaries
and the 5% classification. The permitted cross-method discrepancy
is 1e−6 normalized by each target. These checks concern numerical
agreement and sampled admissibility, without clinical interpretation.
