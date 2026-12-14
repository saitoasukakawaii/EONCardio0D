# DOYLE-QUAL-DYN-06B: biventricular Table 2 local calibration

Source: DOI [10.1093/imammb/dqab012](https://doi.org/10.1093/imammb/dqab012),
Tables 1–2, via the already-reviewed source transcription and historical
receipt under validation/literature-refresh/doyle2021 and docs/literature-refresh.
No private PDF is redistributed. The accepted historical 26/27 paper metric
screen and failing Fontan Pp discrepancy remain unchanged.

This extends DYN-06A to the five-storage biventricular model with two
phase-gated ventricular outlets and inlets. Keep 5 L inventory, 1 s period,
30/70% systole/diastole and the source negative systolic reference volumes.
Fit only three unregularized log coordinates Rc, Cls, Crs (scale 1,
bounds ±0.1, all initially zero relative to published values).

Training targets: PAs=125 mmHg (systolic start LV pressure), PAd=71 mmHg
(diastolic end arterial pressure), RVEDV=133 mL (diastolic end RV volume).
Equal numerical weights in mmHg/mL are an explicit calibration convention,
not measured inverse variances. Held-out LVEDV=125 mL, SVl=85.1 mL,
SVr=85.1 mL are reported, not tuned into the objective. Both CO values
are derived from the corresponding stroke and period, and are not new
independent data. Left and right stroke equality is checked by periodic
conservation; PAmean, Ppa and Pp remain unassessed in this inverse test.

Independent source-unit theta maps with fixed-volume periodic closure and
complex-step Jacobian verify sampled pressure extrema, physical volume,
forward flow, rank and local bounded least-squares calibration. The native
explicit-trust trapezoidal and matrix-free-trust BE fits are compared to
their respective discrete references at 500 steps/phase. Original job,
native result, stderr, executable/input identities and numerical receipt
are archived. No historic forward washout or sensitivity-table run is
repeated by this workflow. The new workflow builds one EONOpt-enabled
binary on each platform using the existing pinned revision.

Run from repository root (NumPy/SciPy and EONOpt-enabled CLI required):

    python -B validation/doyle-biventricular-inverse/fit_biventricular.py --exe /path/to/eon-phase-inverse --out results/doyle-biventricular-inverse

The output directory must be new. Three targets for three parameters do
not estimate measurement variance; this is local calibration, not
independent clinical validation, a global identifiability result or UQ.
