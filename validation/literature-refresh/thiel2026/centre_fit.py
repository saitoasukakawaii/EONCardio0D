"""Exploratory adjustment using only the central MAP. Keep primary runs intact."""
import argparse
import csv
from pathlib import Path
from statistics import mean

from run_study import evaluate, cases, write
from thiel_model import Case, CENTRE


def centre_map(figure):
    with figure.open(encoding="utf-8",newline="") as file:
        rows = [row for row in csv.DictReader(file) if row["variable"] == "map" and
                tuple(float(row[k]) for k in ("e","r","dv")) == CENTRE]
    if sorted(row["panel"] for row in rows) != ["1","2","3"] or any(r["flag"] != "read" for r in rows):
        raise ValueError("Need all three central MAP readings")
    return mean(float(r["value"]) for r in rows)


def estimate(exe, target, path):
    """Use integer mL to avoid implying sub-pixel resolution."""
    results = {}

    def delta(x):
        result = evaluate(exe,Case(stressed=x))
        if result["status"] != "settled":
            raise ValueError(f"Unsettled centre at {x} mL")
        results[x] = result["map"]
        return results[x]-target

    lo, hi = 550, 1050
    if not delta(lo) < 0 < delta(hi):
        raise ValueError("Centre MAP outside fixed bracket")
    while hi-lo > 1:
        mid = (lo+hi)//2
        if delta(mid) > 0:
            hi = mid
        else:
            lo = mid
    ordered = sorted(results)
    if any(results[a] >= results[b] for a,b in zip(ordered,ordered[1:])):
        raise ValueError("Non-monotone sampled response")
    chosen = min((lo,hi),key=lambda x:abs(results[x]-target))
    with path.open("x",encoding="utf-8",newline="") as f:
        file = csv.writer(f,lineterminator="\n")
        file.writerow(["stressed","measured_map","computed_map","chosen"])
        for x,value in results.items():
            file.writerow([x,format(target,".12g"),format(value,".12g"),int(x==chosen)])
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figure", type=Path, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    x = estimate(args.exe,centre_map(args.figure),args.out/"fit.csv")
    print("Fixed exploratory inventory", x, flush=True)
    write(args.out/"adjusted.csv",cases("primary",x),args.exe,args.jobs)
    write(args.out/"adjusted_refine.csv",cases("refine",x),args.exe,args.jobs)


if __name__ == "__main__":
    main()
