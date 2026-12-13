# Bjørdalsbakke systemic circulation · prescribed-parameter forward checks

The [2023 paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC10099701/) presents a closed systemic model derived from the [2022 synthetic study](https://doi.org/10.1016/j.mbs.2021.108731) and an open model with constant filling pressure. Its data availability statement offers the longitudinal records and code on request. We compare EON with the [authors' public code](https://github.com/nilibjo/NLB_P3_ExaminingTemporalChanges/tree/9ba1edb3bf4433f03769eeee5f8cd7bf5c9dc659/PaperResults_CODE/Models) from the [2024 follow-up](https://doi.org/10.1186/s12938-024-01242-y), and separately test the **2023 closed and open equations as printed**. No individual records, 2022 synthetic ground truth, inverse estimation or participant-level variability statistics are reconstructed.

## What changes if the printed equation is used?

The distinction is the pressure **driving systemic runoff**. Both implementations measure aortic pressure as `Pao = max(Plv, Psa)`. The 2023 appendix Eqs. 11 and 15 use `Qsys = (Pao − Psv) / Rsys`. In the released Python modules, the local variable `P_ao` in `rhs` is the arterial storage pressure `Psa`. Their `calc_all` calculates runoff first and then changes the displayed `P_ao` to the larger of ventricular and storage pressure. These choices differ during ejection. The public code is a later implementation. We have no evidence of which convention ran in the original study.

| YAML | Scope | Emax / Emin | Rmv | tpeak | Cao | Zao | Rsys |
|---|---|---:|---:|---:|---:|---:|---:|
| [closed](closed.yaml) | Released closed defaults | 3 / 0.3 | .006 | .40 | 1 | .1 | 1 |
| [open](open.yaml) | Released open defaults | 1.5 / .03 | .006 | .32 | 1.13 | .033 | 1.11 |
| [control](control.yaml) | Open defaults with 2023 fixed settings | 1.5 / .055 | .02 | .32 | 1.13 | .033 | 1.11 |
| [eq15](eq15.yaml) | Same settings, printed runoff | 1.5 / .055 | .02 | .32 | 1.13 | .033 | 1.11 |
| [closed_control](closed_control.yaml) | Closed defaults with 2023 fixed settings | 3 / .055 | .02 | .40 | 1 | .1 | 1 |
| [eq11](eq11.yaml) | Same settings, printed runoff | 3 / .055 | .02 | .40 | 1 | .1 | 1 |

Elastances use mmHg/mL, resistances and impedance mmHg·s/mL, compliances mL/mmHg, flow mL/s and time seconds. The fixed settings use the 2023 appendix's lower-pressure Emin choice and Rmv, with the remaining values from the corresponding released defaults. These are **numerical test inputs**, including the unusual closed and open defaults. They carry no interpretation as typical patient values. Compare `control` with `eq15`, and `closed_control` with `eq11`. Only the runoff convention changes within each pair.

All six use HR 73/min, initial left ventricular volume 100 mL, arterial pressure 100 mmHg and thoracic pressure −4 mmHg. Each closed case uses Csv = 15 mL/mmHg and total stressed volume 280 mL (initial venous volume 80 mL). Open cases fix venous and filling pressure at 6 mmHg.

### Mapping the paper to EON

1. **Elastance.** Let `h(t)` be the raw double Hill product with time constants `0.708 tpeak` and `1.677 × 0.708 tpeak` and exponents 1.32 and 21.9. The author code uses `1.672 h(t)`. EON uses `h(t) / max(h)`, so the YAML stores `Ep = Emin` and `Ea = (Emax − Emin) × 1.672 × max(h)`. The maximum is taken continuously over one beat.
2. **Printed runoff.** With fixed venous pressure, `Pao = Psa + Zao Qav`. Eq. 15 becomes `Cao dPsa/dt = (1 − Zao/Rsys) Qav − (Psa − Psv)/Rsys`. Dividing by `1 − Zao/Rsys` gives the same arterial pressure dynamics in the native EON network with equivalent `C* = Cao/(1 − Zao/Rsys)` and `R* = Rsys − Zao`. Initial equivalent volume is `100 C*`. Physical systemic flow is reconstructed from `Pao` and the original Rsys. The equivalent capacitor volume is a computational state. Physical arterial volume would be `Cao Psa`. This reduction assumes fixed Psv.
3. **Closed runoff.** In Eqs. 10–11 venous pressure varies with stored volume. The exact additional runoff relative to the released code is `δQ = max(Plv − Psa, 0)/Rsys = Zao Qav/Rsys`. The driver uses symmetric operator splitting. A production EON RK4 half-step is followed by the additional transfer for a full step h and then a second EON half-step. In the transfer subproblem LV is frozen, `dVsa/dt = −δQ` and `dVsv/dt = δQ`. The open-valve pressure gap therefore grows at rate `gap/(Rsys Cao)`. The exact substep transfers `Cao × gap × expm1(h/(Rsys Cao))` mL from arteries to veins, zero for a closed valve. The exponent is dimensionless because `Rsys Cao` is in seconds. Both the baseline and the transfer conserve stressed blood volume. The composed method is second order for smooth segments. The separate DOP853 reference uses the unsplit three-state equations.

**Run Eq. 11 using the supplied driver.** The YAML holds physical constants identical to the closed control. The standalone generic CLI would omit the additional transfer. The driver selects the correction by case name. No core solver code is modified.

## Measured results

[Run 49083731223](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49083731223) passed all six comparisons. The archived [metrics](results/metrics.csv) include reference values. The largest absolute difference in measured aortic pressure across 600 samples is 1.46 × 10⁻⁵ mmHg. [Peak stressed volume drift](results/volume.txt) across all closed cases was 3.47 × 10⁻¹² mL or less.

| EON case | Systolic / diastolic (mmHg) | SV (mL) | CO (L/min) |
|---|---:|---:|---:|
| Closed defaults | 68.390 / 42.428 | 32.084 | 2.342 |
| Open defaults | 240.656 / 146.584 | 142.217 | 10.382 |
| Open control | 116.071 / 73.060 | 65.224 | 4.761 |
| Printed Eq. 15 | 114.299 / 71.949 | 66.070 | 4.823 |
| Closed control | 139.888 / 76.141 | 76.414 | 5.578 |
| Printed Eq. 11 | 137.128 / 72.430 | 80.207 | 5.855 |

In the matched closed pair, Eq. 11 decreases sampled systolic and diastolic pressures by 2.760 and 3.711 mmHg, increases SV by 3.792 mL and CO by 0.27685 L/min, and raises sampled mean venous pressure from 7.013 to 7.366 mmHg. Against the unsplit equations, maximum absolute Eq. 11 aortic-pressure error is below 0.000001 mmHg. LV pressure at the last sample differs by 0.002864 mmHg due to the boundary convention described below.

Switching only the runoff rule from the release convention to the printed Eq. 15 lowers the sampled systolic pressure by 1.772 mmHg and raises CO by 0.06175 L/min. This modeling choice exceeds the numerical differences between solvers for identical equations.

**Largest residual.** At the fifth beat's final endpoint, floating-point modulo in the reference gives 0.8219178082191778 s, just below T. EON wraps that phase to zero within tolerance. The double Hill tail is small and nonzero. This accounts for the released closed default's 0.001183 mmHg LV pressure residual, amplified by the small mitral resistance to 0.1972 mL/s. For the released closed default the maximum interior mitral-flow error is 0.000786 mL/s or less. Run `python3 results/endpoint.py` in this directory to inspect the boundary. Both endpoints remain in the pass criteria.

[Native output](results/eon.csv) · [Reference](results/reference.csv) · [Pointwise checks](results/summary.txt). The maximum absolute errors and step-refinement changes are listed in column order time, Plv, Psa, Psv, Pao, Vlv, Qav, Qmv, Qsys. Bounds frozen before the run are 10⁻¹⁰ s, 0.005 mmHg, 0.005 mL and 0.25 mL/s respectively. The [CI archive](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49083731223/artifacts/16663207897) has SHA-256 `ba594e6fee129d05b134055bd0fb8355c8899754654b991772a10d0e8394f608`.

## Offline verification

From the repository root with C++17, Make, yaml-cpp, jsoncpp and Python 3 already installed, run the commands below. No Internet access or third-party Python packages are required.

```sh
SRC=validation/replay/forward-expansion
OUT=build/forward-expansion
mkdir -p "$OUT/ref"
make -j4 build/libeoncardio0d.a
g++ -std=c++17 -O3 -Iinclude "$SRC/forward.cpp" build/libeoncardio0d.a -ljsoncpp -lyaml-cpp -o "$OUT/forward"
"$OUT/forward" "$SRC" > "$OUT/eon.csv"
python3 "$SRC/results/check.py" "$OUT/eon.csv"
```

## Optional reference regeneration

To recompute the references after the offline steps, run the following in the same shell with Internet access. Two unmodified upstream modules are checked by SHA-256 before import. No third-party source or patient records are redistributed.

```sh
UPSTREAM=https://raw.githubusercontent.com/nilibjo/NLB_P3_ExaminingTemporalChanges/9ba1edb3bf4433f03769eeee5f8cd7bf5c9dc659/PaperResults_CODE/Models
for file in scipy_vewk3_MVP.py scipy_vewk3_openloop.py; do
  curl -fsSL "$UPSTREAM/$file" -o "$OUT/ref/$file"
done
python3 -m venv "$OUT/venv"
"$OUT/venv/bin/python" -m pip install numpy==2.2.6 scipy==1.15.3 matplotlib==3.10.3
MPLBACKEND=Agg "$OUT/venv/bin/python" "$SRC/compare.py" "$OUT" "$OUT/ref"
```

The comparison calls the original `solve_to_steady_state` with its defaults for both release models and both controls. The function runs five cycles, without a convergence test. We match its 100 endpoint-inclusive samples of cycle five. EON uses RK4 at 6,336 and 12,672 steps per cycle. The authors use SciPy RK45 with dense evaluation. For Eqs. 11 and 15 the reference separately integrates the untransformed physical variables with DOP853. All reported values use the same 100 phases, without interpolation or phase fitting in EON. The endpoints count twice in the sampled arithmetic pressure mean if the solution is periodic. Stroke volume uses the sampled LV volume range and cardiac output uses SV × 73/1000.
