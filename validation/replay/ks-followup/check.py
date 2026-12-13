"""Offline consistency checks of fit/transfer labels and counts, not paper acceptance."""
import csv
import math
from pathlib import Path
import sys


def check(root):
    def read(name):
        with (root / (name+".csv")).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    for prefix, expected in [("", 24), ("storage_", 36)]:
        table = read(prefix+"tests")
        seen = set()
        counts = {}
        for r in table:
            key = (r["tag"], r["case"], r["metric"])
            if key in seen:
                raise ValueError(key)
            seen.add(key)
            target = float(r.get("paper", r.get("target")))
            tol = float(r["tolerance"])
            value = float(r["computed"])
            if not all(map(math.isfinite, [value, target, tol])) or tol < 0:
                raise ValueError(key)
            within = int(abs(value-target) <= tol)
            if within != int(r["within"]):
                raise ValueError(key)
            fitted = (not prefix and r["case"] == "simple" and r["tag"] != "b_table_simple"
                      and r["metric"] in ["P_LV_max","LV_peak","RV_peak"])
            if fitted != bool(int(r.get("fit_target", 0))):
                raise ValueError(key)
            if not fitted:
                c = counts.setdefault(key[:2], [0, 0])
                c[0] += within
                c[1] += 1

        rows = read(prefix+"summary")
        summaries = {(r["tag"],r["case"]) for r in rows}
        if not prefix:
            if counts.pop(("b_table_simple","simple"))[1] != 5:
                raise ValueError("KS 2006b simplified targets")
        if len(rows) != expected or summaries != set(counts) or len(summaries) != expected:
            raise ValueError("Case coverage")
        for r in rows:
            tag, case = r["tag"], r["case"]
            if not 0 <= float(r["drift"]) < 1e-7 or not float(r["Rpcp"]) > 0:
                raise ValueError(tag)
            n = {"healthy":11, "MS":3, "AR":5, "full":11 if not prefix else 10,
                 "simple":(9 if not prefix else 8) if tag.startswith("a_") else 3}
            c = counts[(tag, case)]
            if c[1] != n[case] or (not prefix and c[0] != int(r["other_within"])):
                raise ValueError((tag,case,c))
        print(prefix+"summary", len(rows), "cases,", len(table), "metrics")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
