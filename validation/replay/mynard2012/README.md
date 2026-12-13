# Aortic valve driven by published transvalvular pressure

[Mynard, Davidson, Penny & Smolich (2012)](https://doi.org/10.1002/cnm.1466), Eqs. 4–7, Tables II–III and Figs. 4–5. This component example tests how the **0D valve opens and closes given a pressure gradient**. The source circulation contains distributed vessels. We prescribe the gradient and omit that circulation entirely. This provides no independent check of pressure, valve flow, ventricular function or wave propagation.

## Reproduce

Run from the repository root with a C++17 compiler, Make, jsoncpp and yaml-cpp development headers and Python 3. No PDF or network required.

```sh
make -j4 build/libeoncardio0d.a
SRC=validation/replay/mynard2012
g++ -std=c++17 -O3 -Iinclude "$SRC/replay.cpp" build/libeoncardio0d.a -ljsoncpp -lyaml-cpp -o build/drive
mkdir -p out
build/drive < "$SRC/fig4.csv" > out/replay.csv
python3 "$SRC/score.py" out
```

`out/replay.csv` contains the pressure, observed area, EON area and analytic solution at each point. `out/metrics.csv` summarizes errors. Add `--strict` to require the full three-case area comparison. **The severe case fails that criterion**. The default regression checks normal and mild area, both stenotic opening indices, and integration accuracy in all three cases. It reports the severe area separately.

## Results

[Native C++ run](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49081567254). Prespecified Fig. 4 threshold from the [first run](https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/49081311813) is mean absolute error (MAE) divided by prescribed maximum area ≤5% for each interval. This is an engineering tolerance for digitization.

| Fig. 4 interval | n | Plot peak cm² | EON peak cm² | MAE cm² | Max error cm² | MAE / Amax |
|---|---:|---:|---:|---:|---:|---:|
| Normal opening to plateau | 59 | 6.786 | 6.790 | 0.03684 | 0.62035 | 0.542% |
| Mild stenosis through closure | 162 | 3.256 | 3.266 | 0.02248 | 0.15678 | 0.661% |
| Severe stenosis through late closure | 204 | 0.672 | 1.019 | 0.23512 | 0.35797 | **23.051% FAIL** |

The independent Fig. 5 opening-state comparison gives mean absolute ζ errors of 0.00462 (mild, 165 points) and 0.00912 (severe, 211 points), both within the 0.05 tolerance. The state is dimensionless. This additional test was introduced after observing the severe Fig. 4 area discrepancy.

The severe opening state approaches 1. Table II gives 6.8 cm² for the connecting vessel and Table III sets Mst = 0.15, implying Amax = 1.02 cm². The plotted area peaks near 0.67 cm². The cause is unresolved. We retain the published parameter and exclude severe area from verified examples.

## Data and assumptions

* `fig4.csv` samples the middle pressure and lower area panels separately every two pixels (2.703 ms). The scale bar spans 148 pixels in 0.2 s. For clipped negative gradients we estimate LV minus AoT from the upper panel using stroke centers and interpolate brief overlaps. The near-zero negative gradient in the normal slow closure phase cannot be resolved reliably, so that interval is excluded. Steep opening strokes produce large pointwise uncertainty. Peak prescribed gradients are 7.86, 22.51 and 94.56 mmHg compared with 8.3, 23 and 95 reported in section 3.1.
* `fig5.csv` samples the visible blue and red opening-state curves independently every four pixels. Time zero is the first visible departure in each panel. Linear interpolation maps EON predictions onto these times within the common window. The last severe sample is 0.116 ms beyond the pressure trace and excluded. No fitted phase offsets or amplitude scaling.
* To repeat extraction with the matching article PDF and PyMuPDF/NumPy, run `python3 digitize.py article.pdf > fig4.csv` and `python3 digitize.py article.pdf --fig5 > fig5.csv` from this directory. Coordinates and the PDF hash are in the script.
* Start each valve closed with Mrg = 0 and zero pressure thresholds. Kvo = Kvc = 0.012, 0.001 and 0.0002 in CGS, Mst = 1, 0.5 and 0.15 respectively. EON advances both flow and motion by RK4 with 64 midpoint pressure holds per sample interval. The nominal 1 cm effective length affects only unscored flow. An independent exponential solution on the same holds checks integration (maximum area difference ≤10⁻⁷ cm² required, observed ≤1.01×10⁻¹¹ cm²).
