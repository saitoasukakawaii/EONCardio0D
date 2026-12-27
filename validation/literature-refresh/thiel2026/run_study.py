"""Reproduce individual rows in protocol.md, including failed interventions."""
import argparse
import csv
import math
from concurrent.futures import ThreadPoolExecutor
import re
from pathlib import Path

from thiel_model import CHALLENGE, GRID, PROBES, Case

OBS = ("map", "co", "pp", "sart_map", "sart_co", "map_change", "co_change")
FIELDS = ("e", "r", "dv", "hr", "stressed", "step_us", "status", "stop_s", "node", "invalid_ml",
          "dose_ml", "max_residual_ml", "min_RA", "min_RV", "min_LA", "min_LV",
          *("pre_"+key for key in OBS), *OBS)
FAILURE = re.compile(r"exited 1: Invalid RK4 state at t=([0-9.]+)\. Volume at (\w+) is (-[0-9.]+) mL\.")


def evaluate(exe, c):
    row = {k: getattr(c, k) for k in FIELDS[:6]}
    try:
        d = c.run(exe)
    except RuntimeError as error:
        match = FAILURE.search(str(error))
        if not match:
            raise
        return dict(row, status="volume_domain", stop_s=float(match[1]),
                    node=match[2], invalid_ml=float(match[3]))
    if (abs(d["initial_ml"]-3900) > 1e-8 or d["steps"] != c.model()["total_steps"] or
            abs(d["dose_ml"]-c.dv) > 1e-5 or d["max_residual_ml"] > 1e-5):
        raise ValueError(f"Integration or inventory mismatch for {c}")
    row.update(status="settled", dose_ml=d["dose_ml"], max_residual_ml=d["max_residual_ml"])
    row.update({"min_"+key: v for key, v in d["minimum_ml"].items()})
    for when, prefix in (("pre","pre_"), ("post","")):
        obs = d[when]
        row.update({prefix+k: obs[k] for k in OBS})
        if abs(obs["map_change"]) > .1 or abs(obs["co_change"]) > .01:
            row["status"] = "unsettled"
    for key, value in row.items():
        if key != "status" and not math.isfinite(value):
            raise ValueError(f"Nonfinite {key} for {c}")
    return row


def cases(study, stressed=550):
    if study == "primary":
        return [Case(*x, stressed=stressed) for x in GRID]
    if study == "rate":
        return [Case(*x, hr=hr, stressed=stressed) for hr in (60,85) for x in GRID]
    if study == "refine":
        return [Case(*x, step_us=step, stressed=stressed) for x in PROBES+CHALLENGE for step in (100,50)]
    raise ValueError(study)


def write(path, conditions, exe, jobs, extras=()):
    if path.exists():
        raise FileExistsError(f"{path} already exists, use a fresh output directory")
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with path.open("x", encoding="utf-8", newline="") as f, ThreadPoolExecutor(jobs) as pool:
        writer = csv.DictWriter(f, fieldnames=(*FIELDS,*extras), lineterminator="\n")
        writer.writeheader()
        for c,result in zip(conditions,pool.map(lambda c: evaluate(exe,c),conditions)):
            result.update({k:getattr(c,k) for k in extras})
            counts[result["status"]] = counts.get(result["status"], 0)+1
            writer.writerow({k: format(v,".12g") if isinstance(v,float) else v for k,v in result.items()})
            f.flush()
    print(path.name, counts, flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--study", choices=("primary","refine","rate","all"), default="all")
    ap.add_argument("--stressed", type=float, default=550)
    args = ap.parse_args()
    for name in (("refine","primary","rate") if args.study == "all" else (args.study,)):
        write(args.out/(name+".csv"), cases(name,args.stressed), args.exe, args.jobs)


if __name__ == "__main__":
    main()
