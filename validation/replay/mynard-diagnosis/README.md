# Mynard 2012 · valve area checks

[Study](https://doi.org/10.1002/cnm.1466) · [native EON run](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49082736829) · [earlier aortic tests](../mynard2012/README.md)

Two questions can be answered with different levels of evidence. The aortic discrepancy is visible directly in the published plots. Four additional 0D experiments test EON's response to a prescribed pressure gradient. **Severe aortic area remains unresolved**. The successful CI status applies to the four new experiments.

## 1. Is the severe aortic mismatch caused by the integrator?

Equations 4–5 with Mrg = 0 give Aeff = ζ × Mst × Aann. Multiply the **published** Fig. 5 index by the maximum area from Tables II–III and compare directly to the **published** Fig. 4 area. This calculation uses neither EON nor a pressure waveform.

![Cross-figure check of mild and severe aortic area](plots/area.svg)

| Quantity | Mild | Severe |
|---|---:|---:|
| Table II area × Table III multiplier (cm²) | 6.8 × 0.5 = 3.4 | 6.8 × 0.15 = 1.02 |
| Peak ζ read from Fig. 5 | 0.9609 | 0.9987 |
| Peak ζ required by Fig. 4 and the tables | 0.9577 | 0.6591 |
| Median Aeff / ζ on plateau (cm²) | 3.393 | 0.673 |
| Sensitivity range (cm²) | 3.306–3.480 | 0.607–0.740 |
| Implied Mst at 6.8 cm² | 0.4990 | 0.0990 |
| Mean absolute area error using the tables (cm²) | 0.0150 | 0.2330 |

**Interpretation.** Even a perfect pressure waveform and integrator cannot simultaneously match the reported severe peaks with these parameters. The peak check is independent of time alignment. Adding nonnegative regurgitant area at fixed maximum can only increase area at a given ζ. The mild case also argues against a uniform ordinate scaling error affecting both panels.

The figures constrain the **product** Mst × Aann. Keeping 6.8 cm² and trying Mst = 0.10 gives 0.68 cm² and reduces cross-figure MAE to 0.0101 cm². Alternatively, keeping 0.15 implies an annulus of 4.49 cm². Neither explanation identifies what the authors actually used. The first is a post hoc hypothesis in `aortic.py` only. No published parameter, passing threshold or EON model has been changed. Searches by title and DOI for an erratum or corrigendum and inspection of the [Wiley](https://onlinelibrary.wiley.com/doi/10.1002/cnm.1466) and [PubMed](https://pubmed.ncbi.nlm.nih.gov/25364842/) records found no confirming correction.

**Measurement sensitivity.** The overlapping traces contain 161 mild and 204 severe samples, with 89 and 96 samples at ζ ≥ 0.9 for the well-conditioned ratio. Linear interpolation uses the [original digitizations](../mynard2012). The 81 combinations independently perturb the Fig. 4 time scale by ±1%, Fig. 5 timing by ±4 pixels, area by ±3 pixels and opening index by ±4 pixels, each including zero. Ranges show deterministic sensitivity. They carry no probabilistic interpretation. [Full diagnostics](results/diagnosis.txt).

## 2. Does 0D EON recover the pulmonary and mitral area curves?

![Native EON and digitized areas](plots/valves.svg)

| Figure | Experiment | n | MAE (cm²) | Largest error (cm²) | MAE / Amax |
|---|---|---:|---:|---:|---:|
| 6 | Normal pulmonary | 168 | 0.0883 | 0.2487 | 1.244% |
| 6 | Pulmonary hypertension | 159 | 0.1518 | 0.3426 | 2.138% |
| 7 | Normal mitral | 189 | 0.1535 | 0.3795 | 1.994% |
| 7 | Mitral stenosis | 191 | 0.0040 | 0.1080 | 0.173% |

The pulmonary hypertension notch reaches 4.288 cm² versus 3.954 in the plot at the same sampled time. The secondary peak occurs 15.47 ms later in EON. In the normal mitral case, the second trough is 3.490 versus 3.839 cm² and the late peak occurs 9.30 ms later. Broad peaks make the sampled peak time sensitive to line width. Timing is reported descriptively. The panels above show every fourth measured sample. Scoring covers all 707 samples.

**Scope.** Only transvalvular pressure from the middle panel drives the native `MynardValve` between prescribed pressure nodes. The lower area panel is held out for scoring. Each window starts near forward opening with ζ and flow zero and ends before the gradient is clipped. The late closure tail is excluded. Fig. 7 uses the contiguous opening window on the right of each case. The original study contains distributed vessels. No wave propagation, 1D coupling, closed circulation, valve flow accuracy or disease-induced pressure prediction is assessed here.

**Parameters.** Pulmonary Aann = 7.1 cm² with Kvo = Kvc = 0.02 in both conditions. Mitral Aann = 7.7 cm² with Kvo = 0.03 and Kvc = 0.04. Only mitral stenosis has Mst = 0.3, otherwise 1. All use Mrg = 0, zero thresholds and CGS rates with 1333.22 dyn/cm² per mmHg. The nominal 1 cm length affects unscored flow. Heart rate in the minimal YAML is unused. Time comes from the plotted 0.2 s bars.

**Numerical controls.** The pre-run thresholds require per-series MAE / Amax ≤ 5% and ≤ 10⁻⁴ cm² for both the 64-to-128 substep change and the discrepancy from an independent analytic solution. Native RK4 uses midpoint pressure holds. The analytic solution integrates the linear pressure ramps exactly, splitting at zero before evaluating the exponential laws of Eqs. 6–7. Largest changes are 1.86×10⁻⁵ and 1.50×10⁻⁶ cm² or less, respectively. An independent ±0.5-pixel pressure-zero test raises normalized MAE to at most 3.393% across these cases.

[Raw EON output](results/replay.csv) · [Metrics](results/metrics.csv) · [Feature errors](results/report.txt) · [CI archive](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49082736829/artifacts/16663081302)

## Reproduce

From the repository root with C++17, Make, jsoncpp, yaml-cpp and Python 3. The input CSVs are included. No PDF or Internet access is needed.

```sh
SRC=validation/replay/mynard-diagnosis
OUT=build/mynard-diagnosis
mkdir -p "$OUT"
python3 "$SRC/aortic.py" "$OUT"
make -j4 build/libeoncardio0d.a
g++ -std=c++17 -O3 -Iinclude "$SRC/replay.cpp" build/libeoncardio0d.a -ljsoncpp -lyaml-cpp -o "$OUT/drive"
"$OUT/drive" < "$SRC/fig67.csv" > "$OUT/replay.csv"
python3 "$SRC/score.py" "$OUT"
python3 "$SRC/plots/draw.py" "$OUT/aortic.csv" > "$OUT/area.svg"
python3 "$SRC/plots/valves.py" "$OUT/replay.csv" > "$OUT/valves.svg"
```

To audit the extraction with the matching article copy and PyMuPDF/NumPy, run `python3 "$SRC/digitize.py" article.pdf > "$OUT/fig67.csv"`. The script records the PDF hash, plot scales, crop bounds and masks for labels. The [committed run](https://github.com/saitoasukakawaii/EONCardio0D/commit/d8758c49e0812c1fec80af19c2ab4377f7386989) produced the archived measurements. SHA-256 of the downloaded CI archive is `6a696b2abc64c3972f6859d6f77a13213cdb1fe14688647339e3fc8ab650f11e`.
