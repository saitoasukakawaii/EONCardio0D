"""Check the standalone CLI linear case on its last complete heartbeat."""
import csv
import sys
from statistics import fmean

with open(sys.argv[1], newline="") as f:
    rows = list(csv.DictReader(f))
if len(rows) != 3200:
    raise ValueError("Unexpected output size")
p = [float(row["P_AO"]) for row in rows]
v = [float(row["V_LV"]) - 50/1.375 for row in rows]
sv = max(v)-min(v)
values = [max(p), min(p), fmean(p), max(p)-min(p), sv, sv*.075]
print("CLI_LINEAR", values)
for x, target, tol in zip(values, [112.93,68.48,86.22,44.45,61.91,4.64], [1,1,1,1,1,.1]):
    if not abs(x-target) <= tol:
        raise ValueError((x,target,tol))
