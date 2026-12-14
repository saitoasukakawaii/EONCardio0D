# DOYLE-QUAL-DYN-06C: failing Fontan pressure-only calibration and Pp discrepancy

Use the existing source transcription and archived receipt for DOI
10.1093/imammb/dqab012, Tables 1–2. The original forward result remains
26/27 within 5%, failing Fontan Pp=11.16961 vs published 13 mmHg.
No PDF is copied or new clinical data inferred.

Two bounded log coordinates Rc and Cls (scale 1, bounds ±0.1, zero initial)
fit only published PAs=98 and PAd=75 mmHg. Inventory 5 L, period 0.78 s,
phase-gated topology, source negative reference volume and all other
parameters remain unchanged. LVEDV=188 mL and SVl=37.8 mL are held out.
COl and PAmean are derived, not independent fit rows. Pp and reconstructed
intermediate Ppa are diagnostic mean pressures, NOT training targets.

In addition to four literature-summary rows, the job contains 204
zero-weight pressure diagnostic samples (p and v, both phases, every
10 steps). These are not published pointwise measurements; their targets
are schema-required zero placeholders and do not enter the loss.
Native means are reconstructed with the scheme's theta quadrature on
the sampled grid, retaining separate phase endpoint samples. Independent
7x7 augmented affine theta maps in source units solve the fixed-volume
orbit and integrate the two pressures at the full 500 steps/phase grid.
They separately check native sampled predictions, sampled quadrature
and full-grid quadrature difference (<0.01 mmHg), physical volume,
forward flow, phase extrema, closure, transforms and projected gradient.
Two native inverse jobs are run per platform (explicit trust/TR and
matrix-free trust/BE).

The four-coordinate reference-only design [Rc, Cls, Cp, Rv+Rpa] has
two pressure observations and rank two at the calibration point.
Compute the local Rc/Cls compensation and conditional Pp derivatives;
then re-fit Rc/Cls at each of four finite diagnostic points (±0.05 log
shift in Cp or Rv+Rpa, one at a time). These are not native optimization
runs or global feasibility bounds. Check invariance of storage metrics
when the two series resistances are split differently with fixed sum;
reconstructed intermediate Ppa is explicitly split-dependent.

No Pp target fitting, historical gate modification, claimed erratum,
statistical coverage or clinical requalification. Full results report
the retained Pp discrepancy separately from numerical acceptance.
The source and executable identities, original job/result/stderr and
receipts are archived by a targeted Linux/Windows workflow. No previously
qualified forward washout, sensitivity-table or other inverse case is
replayed in this workflow.

    python -B validation/doyle-failing-inverse/fit_failing.py --exe /path/to/eon-phase-inverse --out results/doyle-failing-inverse

Output directory must be new; NumPy/SciPy and the already-pinned
EONOpt-enabled inverse executable are required.
