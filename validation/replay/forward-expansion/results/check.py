"""Offline regression on frozen references. Only the Python standard library is needed."""
import csv
from math import isfinite
from pathlib import Path
import sys


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


keys = ("time", "plv", "psa", "psv", "pao", "vlv", "qav", "qmv", "qsys")
bounds = (1e-10, .005, .005, .005, .005, .005, .25, .25, .25)
ref = read(Path(__file__).with_name("reference.csv"))
results = read(Path(sys.argv[1]))
cases = ["closed", "open", "control", "eq15", "closed_control", "eq11"]
if len(results) != 1200 or len(ref) != 600:
    raise ValueError("Expected six cases, two native grids and one reference grid")
table = {}
for case in cases:
    def select(rows, n=""):
        group = [r for r in rows if r["case"] == case and r.get("substeps", "") == n]
        if len(group) != 100:
            raise ValueError(f"Missing samples for {case} {n}")
        data = {k: [float(r[k]) for r in group] for k in keys}
        if not all(isfinite(x) for col in data.values() for x in col):
            raise ValueError("Nonfinite samples")
        return data

    fine = select(results, "128")
    for label, other in [("reference", select(ref)), ("coarse", select(results, "64"))]:
        for key, bound in zip(keys, bounds):
            error = max(abs(a-b) for a, b in zip(fine[key], other[key]))
            if error > bound:
                raise ValueError(f"{case} vs {label}: {key} error {error} exceeds {bound}")
    p, v = fine["pao"], fine["vlv"]
    sv = max(v)-min(v)
    table[case] = [max(p), min(p), sv, .073*sv, sum(fine["psv"])/100]
print("case,SBP_mmHg,DBP_mmHg,SV_mL,CO_L_min,mean_sample_Psv_mmHg")
for name, values in table.items():
    print(name, *(f"{v:.8f}" for v in values), sep=",")
for literal, control in [("eq11", "closed_control"), ("eq15", "control")]:
    print(literal+"-"+control, *(f"{a-b:.8f}" for a, b in zip(table[literal], table[control])), sep=",")
