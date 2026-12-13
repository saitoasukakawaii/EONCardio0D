"""Verify the pressure ceiling, common-RAP choice and spread without a solver."""
import csv
from pathlib import Path
import math
import sys

HERE = Path(__file__).resolve().parent


def read(root, name):
    with (root / name).open(encoding="utf-8", newline="") as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]


def require(test):
    if not test:
        raise ValueError("Inconsistent archived Lechuga profile")


def main(root):
    runs = read(root,"native.csv")
    ranges = read(root,"ranges.csv")
    refs = read(HERE.parents[1]/"lechuga","figure6.csv")
    require(len(runs)==83 and len(ranges)==4)
    require(all(math.isfinite(v) for r in runs for v in r.values()))
    for r in runs:
        require(0 <= r["balance"] < 1e-7 and 0 < r["ESV"] < r["EDV"] <= 6/r["Emin"]+.001)
        require(abs(r["EDV"]-r["ESV"]-r["SV"]) < 1e-7)
    for s in refs:
        k = s["subject"]
        g = [r for r in runs if r["subject"]==k and r["tv_factor"]==1]
        require({r["start"] for r in g}==set(range(1,21)))
        a, = [row for row in ranges if row["subject"]==k]
        best = min(g,key=lambda r:r["J_EON"])
        require(best["start"]==a["best"])
        eligible = [r for r in g if r["J_EON"] <= 1.01*best["J_EON"]]
        require(a["n"]==len(eligible))
        for key in ("Rtv","ESV","SV","CO","TV_peak"):
            require(a[key+"_low"] == min(r[key] for r in eligible))
            require(a[key+"_high"] == max(r[key] for r in eligible))
    groups = read(root,"common.csv")
    require(len(groups)==12)
    amounts = {p:sum(r["J"] for r in groups if r["RAP"]==p) for p in [4,6,8]}
    for r in groups:
        require(r["chosen"]==int(r["RAP"]==min(amounts,key=amounts.get)))
        require(math.isclose(r["J_sum"],amounts[r["RAP"]]))
    print("Lechuga checks passed for 83 simulations and three common RAP scenarios")


if __name__=="__main__":
    main(Path(sys.argv[1]) if len(sys.argv)>1 else HERE)
