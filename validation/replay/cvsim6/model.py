"""Convert the original CVSim DC state into a runnable EON model."""
import csv
import math
import sys

with open(sys.argv[1]) as f:
    p = {r["name"]: float(r["value"]) for r in csv.DictReader(f)}
if p["p90"] != 70 or abs(sum(p[f"V{i}"] for i in range(6))-5150) > 1e-7:
    raise ValueError("Unexpected CVSim rest state")
root = math.sqrt(60/70)
print("""# MIT-LCP CVSim-6, 8ae91dd5, DC initialization. mmHg, mL, s.
title: CVSim-6 resting circulation, fixed heart rate, no reflexes
hr: 70
integrator: rk4
steps_per_cycle: 20000
min_cycles: 24
max_cycles: 24
tol: 0.001
modules:""")
for i, (name, c, cs) in enumerate([("LV",9.69,.4), ("SA",2,0), ("SV",100,0),
                                    ("RV",19.29,1.3), ("PA",3.4,0), ("PV",9,0)]):
    kind = "Chamber" if cs else "C"
    ext = 0 if i in (1,2) else -4
    v0 = [15,715,2500,15,90,490][i]
    v = p[f"V{i}"]
    if abs(ext+(v-v0)/c-p[f"P{i}"]) > 1e-8:
        raise ValueError(f"Pressure map mismatch in {name}")
    data = f"type: {kind}, name: {name}, V0: {v0}, Vinit: {v}, Pext: {ext}"
    if cs:
        data += f", Ep: {1/c}, Ea: {1/cs-1/c}, activation: cosine"
        data += f", start: {.12*root}, rise: {.30*root}, fall: {.15*root}"
    else:
        data += f", C: {c}"
    print("  - {"+data+"}")
print("""  - {type: Valve, name: AV, from: LV, to: SA, R: 0.006}
  - {type: R, name: SYS, from: SA, to: SV, R: 1.0}
  - {type: Valve, name: TV, from: SV, to: RV, R: 0.04}
  - {type: Valve, name: PUL, from: RV, to: PA, R: 0.006}
  - {type: R, name: LUNG, from: PA, to: PV, R: 0.07}
  - {type: Valve, name: MV, from: PV, to: LV, R: 0.006}""")
