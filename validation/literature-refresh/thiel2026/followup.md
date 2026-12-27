# Diagnostics after the primary comparison

The 550 mL convention gave 32 right atrial domain failures on the 127-point grid. The −333 mL centre challenge also failed. Independent pressure-state integrations located the first zero of V_RA near 50.02948 s. The following are post hoc diagnostics. They do not replace rows or make a simulated negative volume a valid physical state.

## Pressure and volume bounds

Assume settled periodic flow, a single loop, arithmetic time-mean sinus pressure M in mmHg, forward aortic flow q in mL/s and the cited resistances and compliances. Integrate A8–A13 over a period after the injection. Mean flow is the same in every branch and mean inertial drops vanish. Then

- Mean SART pressure is `M − 0.003 q` and mean SVN pressure is `S = M − (0.053 + Rmc) q`.
- Systemic elastic volume alone is `B = 0.08 M + 0.9 (M − 0.003 q) + 20.5 S`.
- With nonnegative cardiac volumes and the specified zero atrial offsets, mean LA pressure is nonnegative. A2–A7 therefore imply a pulmonary elastic volume of at least `(20.5 × 0.006 + 3.8 × 0.066 + 0.18 × 0.068) q`. Mean RA pressure is `S − 0.01 q`. Since its elastance never exceeds 0.225, mean RA volume is at least `max(0, S − 0.01 q) / 0.225`. Sum these with B for the stronger bound. The other three chamber volumes only increase the required inventory.
- Check both bounds against `550 + ΔV` for each unique Figure 3 triple. Also use `M − 3 mmHg` and `CO + 0.15 L/min` together. Both bounds increase with M and decrease with CO over the grid. This deliberately adverse perturbation is a sensitivity test, without a statistical coverage claim. Report the largest implied starting inventory. Repeat for the native post-intervention means as a consistency check.

These are conditional necessary inequalities for a specified model. A violation cannot identify which assumption failed. Interpolation, MAP and CO definitions, initialization and the unverified exact coefficient set all matter.

## Counterfactual transients

Test the 39 grid rows with negative volume inputs, the centre and three centre challenges. Keep the pressure law and branch parameters fixed. Include the following two diagnostic variants.

1. Move the right atrial coordinate origin by +100 mL in Vinit and V0, subtracting 100 mL from both SVN terms. Pressures, derivatives, effective inventory and the 3900 mL initial total stay invariant. This formally allows the original signed RA coordinate down to −100 mL. The independent signed calculation at the centre reached roughly −79.5 mL in the largest challenge. Report the minimum in original coordinates. On the originally admissible subset, compare MAP and CO against the original run.
2. Preserve the original zero offsets and change only the 10 ms support to 10 s with geometrically scaled ramps. This tests the effect of the withdrawal rate at equal dose. It is outside the article protocol.

For the ambiguous −150 mL centre case, keep 70 bpm fixed and move the original pulse to four evenly spaced phases in the beat containing 50 s. Track first failures and minimum RA volumes. No variant is a treatment scenario or a replacement for the primary result.
