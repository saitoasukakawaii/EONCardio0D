# NEXT-EXT-16: independent Mynard 2012 cross-panel compatibility

This read-only source audit uses the archived Fig. 4 area and Fig. 5
opening digitizations from [the original component replay](../../replay/mynard2012/).
Source DOI: 10.1002/cnm.1466. The original article is not re-digitized here.

With zero regurgitant area, the printed constitutive relation is
A(t) = Amax*zeta(t). No numerical integration, pressure fit, or solver
call is required to test compatibility between the two displayed curves.
Compare at common Fig. 4 timestamps; admit independent ±5 ms shift,
±1% time scale, and ±2 pixels in each ordinate, using the archived
pixel calibrations. These are stated engineering perturbations, not
statistical error bars. Use piecewise-linear extrema over each time
window and exclude points without full common support.

For each point, distance between the observed area interval and
Amax times the opening interval is a conservative lower bound on the
absolute mismatch. Allowing an independent time perturbation per
sample makes the bound weaker than requiring one coherent global
alignment. The intersection of area/opening ratio intervals on the
high-opening plateau gives an additional necessary interval for a
single constant maximum area; it is not a parameter fit.

| Case | Common points | Direct nominal normalized MAE | Robust lower bound | Plateau-compatible Amax (cm2) | Table Amax (cm2) |
|---|---:|---:|---:|---:|---:|
| Mild | 156 | 0.4415% | 0% | 3.3455–3.4417 | 3.4 |
| Severe | 198 | 23.4941% | 16.9532% | 0.6335–0.7033 | 1.02 |

Numbers above were independently computed from the archived CSV values.
Even the relaxed lower bound in this sensitivity envelope exceeds the
existing 5% severe area threshold. This is evidence of a source-figure
incompatibility under the stated assumptions, not proof of a printing
error or a substitute for obtaining original synchronized data. In
particular, the plateau interval is not a new accepted physical parameter.
Do not change original severe parameters, thresholds, or historical
strict status. The distributed circulation and paper flow waveforms
remain unvalidated.

Run without third-party dependencies or long native simulations:

    python validation/literature/mynard-crosspanel/audit.py --out results/mynard-crosspanel

Raw pointwise bounds and a JSON report are archived by CI. Historical
Sharma, Liang and other strict failures remain unchanged and unresolved.
