# Literature refresh: archive unresolved scopes, expand open-source benchmarks

[Thiel 2026](thiel2026/) compares one-time volume changes with Figure 3. Of 127 distinct synthetic inputs, 95 settled and 32 crossed the right atrial volume limit. The study retains the disagreements with the published colour field, the independent zero-crossing check and separate exploratory assumptions.

[Avanzolini 1988 and Drost 2025](cabg2025/) covers Table III and the peripheral-resistance step, figure-based phase diagnostics, four conditional 0D coronary cases, the fixed-resistance volume limit and an exploratory aortic-pressure replacement. The 90% reduction waveform misses the declared limit. The multiscale traces are separate measurements and are excluded from 0D acceptance.

[Regazzoni 2022 mechanical energy](regazzoni2022/) checks 28 traces and four daily work values. Two readings of the printed valve law fail to recover the chamber split. The graph-derived candidate is conditional and retains a right ventricular discrepancy in periodic operation. A separate [KS pressure-work experiment](regazzoni2022/interfaces.md) uses the new [stage diagnostics](../../docs/energy.md).

[Ozturk 2022 LP figures](ozturk2022/) compares 30 vector traces with the published tables and raster Figure 5. An [independent CSV tool](../../docs/trace-diagnostics.md) checks time-weighted measurements and pressure-volume integrals. A [prescribed flow source](ozturk2022/transfer/) replays four published curves on a synthetic load with an analytic periodic solution. The archive retains discrepant origins, endpoint gaps, unsuccessful waveform hypotheses and the follow-up smoothing experiment.

[Rosalia 2021 chamber](rosalia2021/) implements the public variable-compliance equations. Nine transient tests use independent Radau references. The three small-signal equivalents also run in the standard network. The comparison separates geometric volume, transport and pressure-dependent fluid compression.

[Curcio 2020 refill and feedback](curcio2020/) checks all four calibrated input sets, 439 observation markers and 24 model paths. Figure 3d exceeds an analytic heart-rate bound. The experiment preserves an initial integration discrepancy and tests a step-doubling option. The [fit and sensitivity comparison](curcio2020/observations.md) distinguishes the printed values from results of resampling and regrouping.

[Tlałka 2026 lower body negative pressure](tlalka2026/) checks the 11-compartment mechanics in a pure 0D network. The separate feedback experiment uses delays of 0.2, 2 and 5 s. It retains the missing agreement in 1 of 135 simulated window averages, the distinction between LV volume excursion and net aortic transport, and the source loss discrepancies. It is outside the historical ODE/DAE totals.

[Tlałka Figures 3, 6 and 7](tlalka2026/figures/) compare 122 visible simulated readings and 27 experimental ratios. The initial PV loop misses the reverse coverage criterion. Pump work is checked against a separate pressure-state integral.

[Zenker 2007 mean flow](zenker2007/README.md) uses the archived MATLAB supplement as a source of inputs. It checks 306 fixed-drive end states, a one-hour volume perturbation and 279 digitized readings. The direct steady calculation also reports the low-volume zero-output branch.

The independent [two-parameter](zenker2007/inference/) and [three-parameter](zenker2007/resistance/) studies address Figures 5–7, the influence of smoothing and prior width, and the limits of inferring model parameters from paired arterial pressures. Their image comparisons test projections. The author draws and posterior densities are unavailable.

[Kung 2014 exercise circulation](kung2014/README.md) tests a new equation-based reconstruction against 12 published examples, with an independent pulmonary replay using the author's simulated waveforms. The timing sensitivity study and signed ventricular elastance interval are reported separately.

[Generic YAML exercise models](kung2014/source-results.md) reproduce 12 historical program runs across 396 channels and compare the public 11-channel waveforms under three text-precision assumptions. The default valve projection comparison is retained.

[Periodic boundaries and vessel dynamics](periodic-boundaries/README.md) covers synthetic equation checks for Pfaller, Babbs and Drost, plus a tree solver comparison. It preserves the previous study classifications.

[Pressure-volume work and two-port transport](pressure-volume/README.md) uses Sharma and Lechuga model inputs to separate observed path work from loop closure, and valve transport from chamber excursion.

The archive is a scope-level administrative disposition, not a physics verdict. It preserves all old passing and failing evidence in place and references the immutable main baseline. No existing criterion is relaxed. The metadata audit reads the historical registry only. Existing verified examples remain eligible and historical strict audit still fails where it failed previously. Reopening requires new primary evidence or demonstrated implementation error. Do not automatically schedule archived heavy runs.

## Naghavi et al. 2024

DOI 10.1016/j.artmed.2024.102995, Appendix Table 2 and methods. Author source MIT, pinned in sources.json. The author numerical solver offers exact max and a smoothed valve. This initial protocol uses only exact max (no leakage), fixed 75 bpm and the baseline five-volume closed loop. Use the raw Pa/ms values from BaselineCase.py, not rounded table or ModularCirc adaptation. Units: 133.322 Pa/mmHg, 1000 ms/s. Native mixed pressure is a Ees (V-V0) + (1-a) A expm1(B(V-V0)); a is cosine until transition, followed by exponential relaxation. Native RK4 uses the actual volume tangent in its local stability screen. This law is RK4-only, excludes diaphragm attachments, and has no GUI validation.

Fixed first and fifteenth beats, 1 ms sample interval, native steps 0.1 and 0.05 ms versus independent Pa/ms DOP853. Predeclared limits: maximum absolute errors 0.03 mL, 0.03 mmHg, 0.5 mL/s, inventory drift 1e-7 mL. Both resolutions must pass. Preserve raw output and receipt even if a criterion fails. No source author executable, PINN, parameter inversion, animal data or clinical acceptance is claimed here. Status remains pending until observed CI results.

The next candidates are ECLIPSE 2025 (repository access unresolved) and ModularCirc software fixtures. The CABG entry retains its original identifier and screening status because the authors' implementation and some geometric inputs remain unavailable.
