# DOYLE-03 — periodic sensitivity, Tables 3–8

Source: Doyle et al. (2021), DOI 10.1093/imammb/dqab012, uploaded primary paper (PDF pp. 19–21, printed pp. 460–462). The PDF is not redistributed. 260 published coefficients transcribed in source.json; Fontan left-ventricular column names are retained as printed and mapped to Fontan chamber values. Table 1 parameter values, 5-L inventory, fixed cardiac period and 70/30% phase split remain unchanged from the merged Doyle benchmark.

For relative perturbation epsilon of one positive parameter, assemble phase volume matrices with two integral rows for pulmonary pressures. Complex-step differentiates only coefficient matrices; Frechet matrix-exponential derivatives and the constrained fixed-point equation give the periodic initial-state derivative. The conserved inventory row is replaced by sum(dx)=0. The two-sided event pressure limits remain distinct. Mean pulmonary pressures use exact integral states; CO and SV are related by the fixed period. Do not fit to rounded published sensitivities.

Independently compare with explicit pressure/flow equations integrated by DOP853 from independently solved perturbed periodic initial states. Central steps 1e-3 and 1e-4; original-paper-style forward steps 1e-4 and 1e-5. The independent sampler checks the arterial extrema occur at the declared phase boundary; this is a sampled check, not a global proof for arbitrary parameters. No 100-beat washout or historical waveform replay. All comparisons are dimensionless; numerical limits frozen in source.json, paper screen absolute 0.02, with separate printed rounding criterion (0.005 or 0.00005 for scientific-notation coefficients). Paper mismatches are not automatically a code failure and must never be hidden. Engineering CI fails if independent derivatives or conservation/cycle tangents disagree. This is an independent research benchmark, not production Network support or clinical validation.

Run:
```sh
python -m pip install numpy==2.3.5 scipy==1.17.0
python validation/doyle-sensitivity/sensitivity.py --out results/doyle-sensitivity
```

The existing smooth-BE shooting module from PR 89 does not implement discontinuous phase-dependent topology or negative systolic reference volume. General production integration requires explicit phase transition and time-scheduled valves, an inventory-preserving reset map, and independent verification of tangent propagation across the fixed events. Do not approximate these using a pressure diode or smooth elastance.
