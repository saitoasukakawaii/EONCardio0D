# DOYLE-QUAL-DYN-06H · Minimum changes and identifiability

Use the [06G model and reporting conventions](FILLING.md) at 5000 mL.
Write each parameter as its source value times (1 + z). The two
resistances Rv and Rpa share one scale. The d coordinate changes
phase duration at fixed period. Keep the 06G bounds, converting the
first two log intervals into relative coordinates.

## How much change was sufficient?

Minimize either max |z| or the sum of squared z entries, constrained
by all eight target-relative errors. SLSQP uses three starts and a
4.9999% fitting band to leave numerical margin inside 5%. The JSON
reports the Euclidean norm for the squared objective. The following
are rounded relative changes in percent. Use full precision from
the receipt for replay because some errors nearly touch the limit.

| Coordinate | Minimax | Least squares in z |
|---|---:|---:|
| Rc | −0.222 | −0.289 |
| Cls | +5.491 | +5.319 |
| Cp | −8.048 | −4.511 |
| Rv + Rpa | −8.048 | −9.081 |
| Rpv | +8.048 | +6.770 |
| Cd | −8.048 | −10.177 |
| d | −8.048 | −7.370 |

The local minimax candidate gives an observed upper estimate of
8.04837% on the required largest change. The independent mL/s
trapezoidal replay and DOP853 both check the actual 5% band.
Nonnegative least squares checks first-order stationarity using
active face gradients. These checks do not certify global optimality.

## What can be ruled out?

Apply the [06F identity](DYNAMICS.md) to a whole relative box of
radius r. For the lower bound on a, maximize the decay coefficient
using maximum d and minimum Cd, Cp and Rpv. For the upper bound on b
use minimum Cp and series resistance. In the pressure identity

    Pp = (E − a B)/Cd + B [ Rpv/(d T) + (1 − d)(b − a)/Cp ]

substitute maximum E, minimum a and maximum b. The first numerator
is positive after substitution, allowing minimum Cd. Use maximum
Rpv, minimum d and minimum Cp. The resulting coefficient of B is
positive, allowing maximum B. At r = 0 the vascular parameters are
fixed, giving a tighter bound than 06F's ±10% vascular box.

At r = 1.65% the rational ceiling is below 12.34829 mmHg, strictly
below 12.35. The next basis point is unresolved by this inequality.
The exclusion assumes continuous periodic forward flow. It does not
depend on the optimizer. The gap to the numerical candidate remains open.

## What can the summaries distinguish?

Differentiate the eight target-normalized predictions with respect
to z using centered steps 1e−5 and 5e−6. PAmean follows from PAs
and PAd, and COl follows from SVl at fixed period. Both fitted points
have numerical rank 6 at an absolute singular-value threshold of 1e−7.
The local null direction is dominated by Rpv and Cd.

Shift Rpv by ±4 percentage points of its source value from the
minimax point, then refit the other six coordinates to that point's
predictions in the original 06G box. These two examples do not have
to obey the minimax radius. They agree with the eight normalized
predictions to within 1e−8 yet imply LVEDP of about 7.50 and 7.06
mmHg. Adding a hypothetical independent LVEDP = LVEDV/Cd row scaled
by 0.188/0.028 mmHg raises the local rank to 7. This is a model
sensitivity calculation. No new measurement, global uniqueness,
statistical precision or historical paper requalification is implied.

Run here with NumPy 2.3.5 and SciPy 1.17.0.

    OPENBLAS_NUM_THREADS=1 python perturbation.py > perturbation.json
    python -m unittest -v
