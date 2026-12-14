# DOYLE-QUAL-DYN-06A: healthy Fontan literature calibration

Source: DOI [10.1093/imammb/dqab012](https://doi.org/10.1093/imammb/dqab012),
Tables 1–2, via the existing reviewed source transcription in
`validation/literature-refresh/doyle2021/doyle2021.py` and its archived
receipt. No private PDF is copied. The historical forward qualification
(26/27 paper values within 5%, failing Fontan Pp miss) is not changed.

This is the first *rounded published-target* inverse qualification rather
than a manufactured-target test. Use only the healthy Fontan case at 5 L
inventory and 1 s period. The two series resistances Rv/Rpa remain a single
effective branch with the original sum; neither is independently inferred.

Freeze two unregularized log coordinates (Rc and systolic LV compliance
Cls), original values as initial coordinates, scale 1 and bounds ±0.1.
Train on published PAs=118 and PAd=71 mmHg with equal numerical weights.
Their native observations are the systolic start LV pressure and diastolic
end arterial pressure, respectively. The independent reference checks these
are the actual extrema of the sampled periodic orbit. No other metric
enters the objective. Report LVEDV=0.089 L and SVl=0.0739 L as held-out
summaries. COl=4.47 L/min is compared to 60*SVl/period_s and explicitly
not an independent observation. PAmean, Ppa and Pp are unassessed here.
Weights are not an inferred noise model; two rounded targets for two fitted
coordinates provide no residual degrees of freedom for a noise estimate.

An independent source-unit (L, min, mmHg) discrete affine theta recurrence
solves the fixed 5 L periodic state. It uses the source constitutive values
and edges, not native C++ trajectory or derivative routines. Complex-step
Jacobian and SciPy bounded least squares provide a local reference. Check
positive volumes, forward flow, periodic closure, phase-boundary extrema,
two-column rank, original model identities, fitted transforms, target
roles, native stationary fit, predictions and backend action counters.
Compare native explicit trust (trapezoidal) and matrix-free trust (backward
Euler), 500 steps per phase, against their respective discrete references.
This is two new bounded native inverse jobs on each platform; no repeated
historical washout, sensitivity-table replay, or existing benchmark reset.

Run from repository root:

```sh
python -B validation/doyle-literature-inverse/fit_table2.py --exe /path/to/eon-phase-inverse --out results/doyle-literature-inverse
```

Requires NumPy/SciPy and an explicitly built EONOpt-enabled CLI. CI pins
the already-qualified upstream EONOpt revision and archives original job
bytes, native result, stderr, and receipts with SHA-256 identities for both
cases. The output directory must be new. Raw results and report are retained
without publishing a binary. Hashes support consistency and traceability;
they do not authenticate the original paper or establish clinical validity.
Held-out errors are disclosed rather than tuned into the acceptance gate.
No global-optimum, parameter uncertainty or physiological acceptance claim.
