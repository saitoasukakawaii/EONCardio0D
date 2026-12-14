# LIT-REFRESH-03 — Zenker corrected passive ventricular filling

Primary article: Zenker, Rubin, Clermont (2007), https://doi.org/10.1371/journal.pcbi.0030204, Methods, equations 6–13 and Fig. 9. Published erratum: https://doi.org/10.1371/journal.pcbi.1007155 (2019). Author MATLAB supplement: https://doi.org/10.1371/journal.pcbi.0030204.sd001, not retrieved in this iteration.

The source provides P0 = 2.03 mmHg, V0 = 7.14 mL, k = 0.066 /mL. The isolated law assumes constant CVP and an ideal inflow diode. With P(V)=P0*expm1(k*(V-V0)), dV/dt=max(0,(CVP-P(V))/R). For an open valve, y=exp[-k*(V-V0)] satisfies y'=-k*(P0+CVP)*y/R+k*P0/R. This explicitly uses the positive corrected k3. The closed branch keeps volume unchanged. The code is an opt-in experimental C++17 kernel, not wired into the production simulator.

Six synthetic prescribed resistance/CVP/ESV fixtures (including closed-valve and equilibrium cases) are independent of paper patient or animal measurements. Compare 201 samples per case against DOP853 on the original differential equation, never calling the C++ formula in the verifier. Predeclared max volume error <=1e-8 mL; require monotonicity, equilibrium bound, zero flow when closed, semigroup consistency, and reject negative duration. Fixed reservoir means this is not a closed-loop blood-inventory test. Full five-state dynamics, baroreflex, Bayesian posterior and Figures 3–4 are pending the original source archive and protocol audit.

Local command:
```sh
c++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror experimental/zenker-filling/replay.cpp -o /tmp/zenker
/tmp/zenker > /tmp/zenker.csv
python experimental/zenker-filling/verify.py /tmp/zenker.csv /tmp/zenker-results
```

The local receipt records the scoped numerical result only. CI is separate and retains raw comparisons. Do not promote a full literature pass or infer clinical performance.
