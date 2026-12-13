# Chugunova et al. 2019 — switched Fontan reference (NEXT-EXT-08)

Source: [Use of mathematical modeling to study pressure regimes in normal and Fontan blood flow circulations](https://doi.org/10.1186/s40929-019-0019-9), Table 1 and Eqs. (1)–(8), (10)–(11), Fig. 3. This is a **distinct earlier publication**, not a reproduction of Doyle et al. 2021 (10.1093/imammb/dqab012). The latter's complete parameter set was not available in this source audit.

## Mathematical scope
Use three compliant blood volumes with total inventory 5 L, instantaneous synchronized valve closure/opening at 0.7 s and 1.0 s, arterial/capillary/pulmonary resistances, and piecewise constant cardiac compliance. The equations exclude the closed branch entirely. Open branches are linear resistors; the periodic solution must satisfy the forward-flow assumption without clipping. Table 1 is transcribed in native mmHg, mL, s units: multiply L and L/mmHg by 1000, multiply mmHg min/L by 0.06. A negative systolic basal-volume intercept (-500 mL) is represented exactly by a +100 mmHg offset at C=5 mL/mmHg, not by negative stored blood.

Page 8 defines d1 for the diastolic forcing and d2 for the systolic forcing, then prints b_d=(0,d2) and b_s=(d1,0). Direct substitution from Eqs. (7)–(8) instead gives b_d=(0,d1), b_s=(d2,0). The independent affine-map code computes both and checks that the literal printed matrix variant yields inadmissible negative volumes. This is a source-notation diagnostic, not a claim about the authors' implementation.

Native replay uses the repository's ResidualNetwork and BE-started BDF2, iterates from a positive non-reference initial state until periodic closure, preserves all three volumes at switches, and reinitializes only algebraic state and derivatives. Both switch-side pressures are recorded at the same time. Independent verification eliminates heart volume analytically, solves the pressure-coordinate periodic fixed point via matrix exponentials, and checks the full native waveform at three resolutions. No native kernel is called by the reference solution. The numerical thresholds are prospective for this new test only, not changes to any existing validation acceptance threshold.

## Run
```sh
cmake -S validation/literature/chugunova2019 -B build-fontan -DCMAKE_BUILD_TYPE=Release
cmake --build build-fontan --config Release
python -m pip install numpy scipy
python validation/literature/chugunova2019/verify.py --exe build-fontan/replay --out results-fontan
```
On Windows use the generated Release/replay.exe. Raw CSV, convergence logs and report.json are retained as CI artifacts. The original Fig. 3 curve has not been digitized or assigned a formal acceptance threshold; the analytical waveform check is not a claim of clinical validation. Existing Liang, Mynard, CVSim and Sharma acceptance results remain unchanged.
