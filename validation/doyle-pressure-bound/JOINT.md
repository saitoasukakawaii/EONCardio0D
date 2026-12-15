# DOYLE-QUAL-DYN-06E · Joint inventory envelope

Run `python joint.py` here. The JSON contains exact rational endpoints
and display approximations. Run `python -m unittest -v` for boundary
tests and `python check_lp.py` with SciPy for an independent mL/s
linear program over 227 boxes. No historical trajectories are rerun.

## Assumptions

Keep the [06D](README.md) periodic forward-flow model and its phase
weights. Vary Cp and R = Rv + Rpa relative to 0.00768 L/mmHg and
2.9 mmHg min/L, with Rpa/R fixed at 15/29. Inventory may vary.
The Rc log interval ±0.1 is conservatively enclosed by factors
[0.9, 10/9] using exp(−0.1) ≥ 0.9. Keep the other 06D constants.
The illustrative ±10% ranges and inventory slices are sensitivity
choices, without a statistical interpretation.

## Construction

Use Q = SVl/T, W = R Q and P = mean Pp. Intersect the 5% bands
for COl and SVl/T, giving Q in [2.774, 3.053076924] L/min (upper
endpoint rounded up here). Also impose

    Rmin Q ≤ W ≤ Rmax Q
    12.35 ≤ P ≤ 13.65
    15.2 ≤ P + (15/29) W ≤ 16.8

The last line uses mean Ppa. These derived quantities constrain
compatibility of rounded summaries without treating them as independent
measurements. Let E− and E+ be the LVEDV limits 0.1786 and 0.1974 L.
Mean vascular volume including reference offsets is

    4.107 + (Ca + Cv)(P + W) + Cp P + Ca Rc Q.

Add at most E+ for mean LV volume and at least

    s (E− − T Q) + d max(E− − T Q, Cd (P − s T Q/Cp − Rpv Q/d)).

This combines the end-systolic minimum with the diastolic filling
bound. Both budgets increase with Cp and Rc at positive P and Q.
Use the lower parameter endpoints for the minimum, upper for the
maximum. Enumerate the vertices of the bounded pressure/flow polytope
and its cut by the plane where the two diastolic bounds coincide.
On each side the objectives are affine. Rational arithmetic preserves
zero-width boxes and exact contacts. Disjoint inventory intervals or
empty pressure/flow intersections exclude the whole box. Overlap
leaves feasibility unresolved, even if both endpoints are attained
in this relaxation. Neither arterial extrema nor the full phase ODE
are imposed.

## Results

At nominal Cp and R, the outer interval is approximately
[5009.9455, 5089.5507] mL. Across the entire ±10% box it widens to
[4975.8334, 5102.7857] mL. Of the 16 closed 5-percentage-point cells,
16 are excluded at 4950 mL, 8 at 5000 mL and 0 at 5050 mL.
These counts do not estimate probabilities or demonstrate feasible
orbits. The historical paper result remains 26/27.
