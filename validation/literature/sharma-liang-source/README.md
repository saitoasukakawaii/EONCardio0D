# NEXT-EXT-24: independent Sharma and Liang source compatibility

Read-only checks from the repository's existing digitizations and
previously transcribed source equations. No new PDF extraction, native
long-run replay, adjustment of original parameters, or changes to
historical acceptance. This is an additional diagnostic, not closure.

## Liang & Liu (2005)

Source DOI 10.1299/jsmec.48.484. With free-wall elasticities eL, eR
and the digitized volumes, the admissible pressure pair as septal
displacement z varies lies on the line

    P = (eL VL, eR VR) + z (-eL, eR).

The normalized perpendicular vector is (eR,eL)/hypot(eL,eR).
Its dot product with the observed pressure error gives the minimum
possible Euclidean pressure discrepancy at that phase, even if an
arbitrary different z is permitted at each of the 100 samples.
The joint RMSE divides by both channels' sample count. Orthogonal
projection separates the irreducible wall-law discrepancy from the
component that could be explained by a different septal displacement.

| Source hypothesis | Archived joint RMSE (mmHg) | Arbitrary-septum lower bound (mmHg) | Also allow common offset and total V0, optimistic lower bound |
|---|---:|---:|---:|
| Printed columns | 20.5671 | 12.8236 | 7.3968 |
| Sorted columns | 7.3989 | 4.9295 | 3.0577 |
| Sorted, both wall scales | 6.4051 | 3.6621 | 2.3950 |

The last column permits unconstrained common pressure offset and total
unstressed-volume correction, fit to ALL points for a best-case lower
bound, not a new accepted parameter. Some optimal corrections are
nonphysical; they deliberately make the lower bound weaker. Thus
altering septal mechanics alone cannot close the source pressure
discrepancy under the retained free-wall assumptions. This is not a
proof of an error in the paper, and cannot identify the unavailable
full circuit parameters. The earlier fitted pressure offset/peak timing
hypotheses and the published-parameter failures remain separate.

## Sharma et al. (2026)

Source DOI 10.3389/fbioe.2026.1841734. Use the archived Fig. 2a ten
postclosure extrema and independently construct the five-state
systemic linear operator (supplementary equations 27–32; parameters
documented in the original source replay). The complex high-frequency
mode sets frequency and damping without fitting them to the plot.
Fit only an affine background and two quadrature amplitudes on the
first three trough/crest pairs. Evaluate the final two pairs at their
original timestamps. An affine-only comparator and an ordinate
perturbation envelope are reported. The latter uses ±2 digitization
pixels and exact linear propagation of the calibration ordinate errors;
it does not cover horizontal readout error, model-form error, or
uncertainty in the source parameter transcription.

This is an approximate local reduced modal response, not a full
reconstruction of the five-state system from measured forcing.
The expected held-out nominal error is about 0.3 mmHg, versus about
1.5 mmHg for the affine-only comparator. It tests compatibility of
the source ringing with the retained mode, not the initial-condition
or valve-closure model, and does not remove the original 57-point
sinus pressure failure. Source pressure timing and amplitude remain
separate checks. Do not reuse the fitted modal amplitudes as physical
initial states or enter the fitted case into verified examples.

Run the independent audit with NumPy:

    python validation/literature/sharma-liang-source/audit.py --out results/sharma-liang-source

CI records both pointwise tables, summary JSON and input file hashes.
