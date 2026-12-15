# DOYLE-QUAL-DYN-06F · Periodic search and filling constraint

For the continuous failing Fontan equations in the [source transcription](../literature-refresh/doyle2021/doyle2021.py),
the LVEDV and SVl bands alone force mean Pp below 12.12123 mmHg.
Table 2 requires at least 12.35 mmHg for a 5% match. This excludes
simultaneous agreement in the [06E box](JOINT.md), including its
previously unresolved cells, for any inventory under the assumptions below.
This result does not correct the paper or alter the historical 26/27 score.

## Continuous-time argument

Use L, min, mmHg. Write T = 0.013, d = 0.7 and s = 0.3. Assume a periodic
orbit, nonnegative Qc, Qvpa and Qpv, constant vascular compliances,
phase gating and the source diastolic LV law with zero offset. Keep
Cd = 0.028, Cv = 0.025 and Rpv = 1.2. Use Cp ≥ 0.006912 and
R = Rv + Rpa ≥ 2.61. There is no assumption of a particular inventory
or a particular Rv/Rpa split in this proof.

Let u = Qvpa, v = Qpv, E = LVEDV, and B = SVl > 0. Both u and v
integrate to B over a period by continuity. Define w to rise linearly
from 0 to 1 in diastole and fall linearly to 0 in systole. Let
a = integral(w v)/B and b = integral(w u)/B. During systole v = 0.
Diastolic mean LV volume equals E − a B by integration by parts.
For pulmonary storage pressure p, Cp p' = u − v. Integrating against
w gives systolic mean p minus diastolic mean p equal to (b − a) B/Cp.
The diastolic resistor law therefore gives cycle mean

    Pp = E/Cd + B [ Rpv/(d T) − a/Cd + s (b − a)/Cp ].

### Lower bound on a

In normalized diastolic time z, differentiation of the filling resistor
law gives

    dv/dz = d T u/(Cp Rpv) − x v
    x = d T (1/Cp + 1/Cd)/Rpv.

For X equal to x at minimum Cp, exp(X z) v(z) is nondecreasing.
Its covariance with z under weight exp(−X z) is nonnegative (the
product of their differences at any two points is nonnegative).
Thus the centroid a is at least that of the decreasing exponential
on [0,1], namely 1/X − 1/(exp(X) − 1). Replacing exp(X) − 1 by
its first six positive Taylor terms gives a rational lower bound
a ≥ 0.38915799, rounded down.

### Upper bound on b

Travel forward from a maximum of u to its next minimum within a cycle.
Pv drops by at most B/Cv since Qc ≥ 0, and p rises by at most B/Cp
since v ≥ 0. Hence the range of u = (Pv − p)/R is at most
B (1/Cv + 1/Cp)/R. The weight w has mean 1/2 and the integral of
the positive part of w − 1/2 is T/8. Subtract the minimum of u when
integrating (w − 1/2) u to obtain

    b ≤ 1/2 + T (1/Cv + 1/Cp)/(8 R) ≤ 0.61498023.

Substitute the rational bounds in the identity. The upper bound on
b − a is positive, so use minimum Cp. The resulting coefficient on B
is positive, so E ≤ 0.1974 and B ≤ 0.03969 give the stated ceiling.
This argument does not certify sparse quadrature, discrete integrators,
reverse flow, a different phase law or changed filling parameters.

## Numerical check

Run `OPENBLAS_NUM_THREADS=1 python dynamics.py > dynamics.json` in
this directory with NumPy 2.3.5 and SciPy 1.17.0. Run
`python -m unittest -v` for the standard-library tests.

The search uses the older inventory screen alone to select 24 cells
across the 5000 and 5050 mL slices. With the source series split,
two SLSQP starts per cell minimize the maximum absolute relative
error across all eight summaries, including derived quantities.
Rc and systolic LV compliance vary by ±0.1 in log coordinates.
Augmented phase exponentials integrate Pp and solve periodic closure.
The objective assumes PA extrema at the switch. At each selected
candidate DOP853 starts from that periodic state and uses explicit
flows to check closure, pressure integrals, ejected volume and both
flow moments. Extrema and flow signs are sampled at 501 points per
phase including both sides of the switch. These are numerical checks.

Best observed maximum errors were 8.9893% at 5000 mL and 7.4886%
at 5050 mL. These are local search outcomes. The exclusion follows
from the continuous inequality independently of optimizer convergence.
