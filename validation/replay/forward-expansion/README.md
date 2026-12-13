# Bjørdalsbakke systemic circulation · prescribed-parameter forward checks

The [2023 paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC10099701/) presents a closed systemic model derived from the [2022 synthetic study](https://doi.org/10.1016/j.mbs.2021.108731) and an open model with constant filling pressure. Its data availability statement offers the longitudinal records and code on request. We compare EON with the [authors' public code](https://github.com/nilibjo/NLB_P3_ExaminingTemporalChanges/tree/9ba1edb3bf4433f03769eeee5f8cd7bf5c9dc659/PaperResults_CODE/Models) from the [2024 follow-up](https://doi.org/10.1186/s12938-024-01242-y), and separately test the **literal 2023 open equations**. No individual records, 2022 synthetic ground truth, inverse estimation or participant-level variability statistics are reconstructed.

## What changes if the printed equation is used?

The distinction is the pressure **driving systemic runoff**. Both implementations measure aortic pressure as `Pao = max(Plv, Psa)`. The 2023 appendix Eqs. 11 and 15 use `Qsys = (Pao − Psv) / Rsys`. In the released Python modules, the local variable `P_ao` in `rhs` is the arterial storage pressure `Psa`. Their `calc_all` calculates runoff first and then changes the displayed `P_ao` to the larger of ventricular and storage pressure. These choices differ during ejection. The public code is a later implementation. We have no evidence of which convention ran in the original study.

| YAML | Scope | Emax / Emin | Rmv | tpeak | Cao | Zao | Rsys |
|---|---|---:|---:|---:|---:|---:|---:|
| [closed](closed.yaml) | Released closed defaults | 3 / 0.3 | .006 | .40 | 1 | .1 | 1 |
| [open](open.yaml) | Released open defaults | 1.5 / .03 | .006 | .32 | 1.13 | .033 | 1.11 |
| [control](control.yaml) | Open defaults with 2023 fixed settings | 1.5 / .055 | .02 | .32 | 1.13 | .033 | 1.11 |
| [eq15](eq15.yaml) | Same settings, printed runoff | 1.5 / .055 | .02 | .32 | 1.13 | .033 | 1.11 |

Units are mmHg, mL and seconds. The fixed settings use the 2023 appendix's lower-pressure Emin choice and Rmv, with the remaining values from the released open defaults. These are **numerical test inputs**, including the unusual closed and open defaults. They carry no interpretation as typical patient values. Compare only `control` with `eq15` to isolate runoff. The printed closed Eq. 11 is outside the present test.

All four use HR 73/min, initial left ventricular volume 100 mL, arterial pressure 100 mmHg and thoracic pressure −4 mmHg. The closed case uses Csv = 15 mL/mmHg and total stressed volume 280 mL (initial venous volume 80 mL). Open cases fix venous and filling pressure at 6 mmHg.

### Two explicit transformations

1. **Elastance.** Let `h(t)` be the raw double Hill product with time constants `0.708 tpeak` and `1.677 × 0.708 tpeak` and exponents 1.32 and 21.9. The author code uses `1.672 h(t)`. EON uses `h(t) / max(h)`, so the YAML stores `Ep = Emin` and `Ea = (Emax − Emin) × 1.672 × max(h)`. The maximum is taken continuously over one beat.
2. **Printed runoff.** With fixed venous pressure, `Pao = Psa + Zao Qav`. Eq. 15 becomes `Cao dPsa/dt = (1 − Zao/Rsys) Qav − (Psa − Psv)/Rsys`. Dividing by `1 − Zao/Rsys` gives the same arterial pressure dynamics in the native EON network with equivalent `C* = Cao/(1 − Zao/Rsys)` and `R* = Rsys − Zao`. Initial equivalent volume is `100 C*`. Physical systemic flow is reconstructed from `Pao` and the original Rsys. The equivalent capacitor volume is a computational state. Physical arterial volume would be `Cao Psa`. This reduction assumes fixed Psv.

## Measured results

[Run 49083363795](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49083363795) passed all four comparisons. The archived [metrics](results/metrics.csv) include reference values. The largest absolute difference in measured aortic pressure across 400 samples is 1.46 × 10⁻⁵ mmHg. Peak stressed volume drift in the closed model was 2.62 × 10⁻¹² mL or less.

| EON case | Systolic / diastolic (mmHg) | SV (mL) | CO (L/min) |
|---|---:|---:|---:|
| Closed defaults | 68.390 / 42.428 | 32.084 | 2.342 |
| Open defaults | 240.656 / 146.584 | 142.217 | 10.382 |
| Control | 116.071 / 73.060 | 65.224 | 4.761 |
| Printed Eq. 15 | 114.299 / 71.949 | 66.070 | 4.823 |

Switching only the runoff rule from the release convention to the printed Eq. 15 lowers the sampled systolic pressure by 1.772 mmHg and raises CO by 0.06175 L/min. This modeling choice exceeds the numerical differences between solvers for identical equations.

**Largest residual.** At the fifth beat's final endpoint, floating-point modulo in the reference gives 0.8219178082191778 s, just below T. EON wraps that phase to zero within tolerance. The double Hill tail is small and nonzero. This accounts for the closed model's 0.001183 mmHg LV pressure residual, amplified by the small mitral resistance to 0.1972 mL/s. Maximum interior mitral-flow error is 0.000786 mL/s or less. Run `python3 results/endpoint.py` in this directory to inspect the boundary. Both endpoints remain in the pass criteria.

[Native output](results/eon.csv) · [Reference](results/reference.csv) · [Pointwise checks](results/summary.txt). The maximum absolute errors and step-refinement changes are listed in column order time, Plv, Psa, Psv, Pao, Vlv, Qav, Qmv, Qsys. Bounds frozen before the run are 10⁻¹⁰ s, 0.005 mmHg, 0.005 mL and 0.25 mL/s respectively. The [CI archive](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49083363795/artifacts/16663132553) has SHA-256 `21c7e59cb3d0dade7a33e1a49b9a2e7b48917e1fbec286b9408e8bcb0503f311`.

## Reproduce

C++17, Make, yaml-cpp and jsoncpp are required. The comparison uses two unmodified Python modules from the authors' repository, checked by SHA-256 before import. No third-party source or patient data are redistributed.

```sh
SRC=validation/replay/forward-expansion
OUT=build/forward-expansion
mkdir -p "$OUT/ref"
make -j4 build/libeoncardio0d.a
g++ -std=c++17 -O3 -Iinclude "$SRC/forward.cpp" build/libeoncardio0d.a -ljsoncpp -lyaml-cpp -o "$OUT/forward"
"$OUT/forward" "$SRC" > "$OUT/eon.csv"
UPSTREAM=https://raw.githubusercontent.com/nilibjo/NLB_P3_ExaminingTemporalChanges/9ba1edb3bf4433f03769eeee5f8cd7bf5c9dc659/PaperResults_CODE/Models
for file in scipy_vewk3_MVP.py scipy_vewk3_openloop.py; do
  curl -fsSL "$UPSTREAM/$file" -o "$OUT/ref/$file"
done
python3 -m venv "$OUT/venv"
"$OUT/venv/bin/python" -m pip install numpy==2.2.6 scipy==1.15.3 matplotlib==3.10.3
MPLBACKEND=Agg "$OUT/venv/bin/python" "$SRC/compare.py" "$OUT" "$OUT/ref"
```

The comparison calls the original `solve_to_steady_state` with its defaults for both release models and the open control. The function runs five cycles, without a convergence test. We match its 100 endpoint-inclusive samples of cycle five. EON uses RK4 at 6,336 and 12,672 steps per cycle. The authors use SciPy RK45 with dense evaluation. For Eq. 15 the reference separately integrates the untransformed physical variables with DOP853. All reported values use the same 100 phases, without interpolation or phase fitting in EON. The endpoints count twice in the sampled arithmetic pressure mean if the solution is periodic. Stroke volume uses the sampled LV volume range and cardiac output uses SV × 73/1000.
