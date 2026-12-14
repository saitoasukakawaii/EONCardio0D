# LIT-REFRESH — signed mean-flow model and ZenCur refill (experimental)

**Scope:** new independent 0D equation verification, not a reproduction of clinical outcomes, the original Zenker figure curves or ZenCur animal data. No change to production solver or the nine frozen historical scopes.

Sources:
- Zenker, Rubin and Clermont (2007), DOI 10.1371/journal.pcbi.0030204, Eqs. 4–24, Table 2, Fig. 9.
- 2019 published erratum DOI 10.1371/journal.pcbi.1007155 changes the sign of k3 in the filling solution.
- Curcio et al. (2020), DOI 10.1155/2020/7936895, Eqs. 11–12, 46–49: https://pmc.ncbi.nlm.nih.gov/articles/PMC7781723/.

**Source discrepancy:** Zenker's printed Eqs. 20 and 24 use dVa/dt = Ic - Ico while the definitions describe Ic as artery-to-vein flow and Ico as vein-to-artery flow. Curcio Eqs. 11 and 46 give dVa/dt = Ico - Ic. The 2019 erratum addresses k3, not the arterial sign. In a pump-off two-compliance limit, the literal sign amplifies a pressure difference instead of dissipating it. The original author MATLAB supplement has not been retrieved; the literal source reproduction is blocked, not declared an author-confirmed erratum. Do not silently rewrite it or promote the variant to a paper pass.

The new kernel uses Zenker Table 2 values in mmHg, mL and seconds and the explicit Curcio signed volume law; optional refill follows Eq.49 (signed, no clipping). It has five mean-flow states ES, ED, Va, Vv and sympathetic drive S; two additional integral ledger states track external and refill volume. ES/ED are beat-characteristic variables, not physical reservoirs added to Va+Vv. This is not an intrabeat pressure or PV-loop simulator.

Four 300 s synthetic fixtures: 5 L baseline; 4.5 L and 0.8 contractility scaling; fixed withdrawal 5 mL/s from t=100 to 150 s; same withdrawal with refill coefficient 1.5 mL/(s mmHg), enabled at 100 s with independently determined reference CVP. Initial ES/ED 20/40 mL and S=0.5 are prescribed numerical inputs, not author experimental values. Reference data are independently computed DOP853 states, not measured trajectories or author output. C++ RK4 aligns both input discontinuities exactly. Every 1 s, compare 13 columns across both resolutions (0.05 and 0.025 s). Per-channel limits are frozen in verify.py. Check inventory and external/refill ledger to 1e-8 mL. The raw signed refill is not a treatment model or clinical prediction. No validation beyond specified parameter ranges and fixtures is implied.

Run:
```sh
c++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror experimental/zencur-meanloop/replay.cpp -o /tmp/meanloop
/tmp/meanloop 20 > /tmp/coarse.csv
/tmp/meanloop 40 > /tmp/fine.csv
python experimental/zencur-meanloop/verify.py /tmp/coarse.csv /tmp/fine.csv /tmp/zencur
```

The local receipt gives independently observed numerical errors for the exact source blobs, with raw output digests. CI will generate fresh CSV and JSON evidence. Do not repeat historical calculations. Before original-paper acceptance, retrieve the MATLAB supplement and check sign, initial states, exact stimulus and figure values; before ZenCur animal-data reproduction, obtain subject-specific parameters and independent raw observations.
