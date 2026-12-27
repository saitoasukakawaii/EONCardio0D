"""Run all twelve Kung 2014 closed loops and check the published scalar outputs.

The native solver runs independently of the optional Clemson ZIP. Supplying
the ZIP also enables sample-by-sample comparisons and a separate clock study.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from io import StringIO
import json
import math
from pathlib import Path
import subprocess

import numpy as np

from circuit import vascular
from observations import archive, compare
from spec import (CLOSED_LIMITS, COLUMNS, DRIFT, HALF_LAST, REFINEMENT, SHA256, DT,
                  heart_rate, oxygen, oxygen_targets, targets)

SCALING = ("bsa","body_scale","pvr_scale","sys_scale","leg_scale")


def run(exe, folder, case, mode):
    name, met = case
    clock = mode == "clock5"
    dt = 20 if clock else int(mode)
    stem = f"{name}{met}-{mode}"
    path = folder/(stem+".csv")
    args = [exe, name, str(met), str(dt), path]
    if clock:
        args.append("clock5")
    result = subprocess.run(args, capture_output=True, text=True, timeout=240)
    if result.returncode not in (0,2):
        raise RuntimeError(f"{stem}: {result.stderr}")
    (folder/(stem+".metrics")).write_text(result.stdout, encoding="utf8")
    row, = csv.DictReader(StringIO(result.stdout))
    data = {k:float(v) for k,v in row.items()}
    if not all(map(math.isfinite,data.values())) or (result.returncode == 0) != (data["drift_ml"] < DRIFT):
        raise ValueError(f"{stem}: invalid inventory or exit status")
    expected = heart_rate(name,met)
    if clock:
        expected = float(format(expected, ".5g"))
    n = math.ceil(240/expected*1e6/dt)
    if abs(data["hr_bpm"]-expected)>1e-10 or data["samples"] != n:
        raise ValueError(f"{stem}: unexpected clock or window")
    wave = np.loadtxt(path, skiprows=1, delimiter=",")
    t = (np.arange(1,12001)*DT-.00002) if clock else np.arange(12001)*DT
    with path.open(encoding="utf8") as stream:
        columns = stream.readline().strip().split(",")
    if (columns != ["time_s",*COLUMNS] or wave.shape != (len(t),len(columns))
            or not np.isfinite(wave).all() or max(abs(wave[:,0]-t)) > 1e-12):
        raise ValueError(f"{stem}: invalid samples")
    channels = dict(zip(COLUMNS, wave[:,1:].T))
    # This is an internal check, independent of comparison to the other solver.
    gap = np.maximum(channels["psv"]-channels["pao"],0)-1.15e-5*channels["qao"]**2
    if min(channels["qao"]) < 0 or min(channels["qav"]) < 0 or max(abs(gap)) > 1e-9:
        raise ValueError(f"{stem}: valve-law inconsistency")
    return data, channels


def waveform_errors(prediction, observed):
    errors = {}
    for k in COLUMNS:
        ref = observed[k]
        y = prediction[k][-len(ref):]
        metrics = compare(y,ref)
        metrics["peak_sample"] = int(np.argmax(abs(y-ref)))
        errors[k] = metrics
    return errors


def evaluate(exe, directory, key, target, observed):
    primary, wave = run(exe, directory, key, "20")
    fine, _ = run(exe, directory, key, "10")
    dc = vascular(*key)
    scaling_error = max(abs(data[k]-dc[k]) for k in SCALING for data in (primary,fine))
    if scaling_error > 1e-10:
        raise ArithmeticError(f"{key}: resistance network mismatch")
    delta = {k:primary[k]-fine[k] for k in target}
    differences = {k:primary[k]-x for k,x in target.items()}
    row = dict(body=key[0], met=key[1], primary=primary, fine=fine, scaling_error=scaling_error,
               signed_errors=differences, step_difference=delta,
               o2_l_per_l=oxygen(*key,primary["co_l_min"]), o2_table=oxygen_targets()[key],
               passed=sum(abs(differences[k]) <= lim for k,lim in CLOSED_LIMITS.items()),
               rounded=sum(abs(differences[k]) <= lim for k,lim in HALF_LAST.items()),
               refined=all(abs(delta[k]) < lim for k,lim in REFINEMENT.items())
                       and max(primary["drift_ml"],fine["drift_ml"]) < DRIFT)
    if observed is not None:
        # Primary: final sample at 12 s. Sensitivity: keep the full-precision
        # result, independently run the five-digit HR and 11.99998 s endpoint.
        row["wave"] = waveform_errors(wave, observed)
        clock, other = run(exe, directory, key, "clock5")
        row["clock5"] = dict(metrics=clock, wave=waveform_errors(other, observed))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True, help="path to eon-kung2014")
    parser.add_argument("--archive", type=Path, help="optional original fontan_exercise.zip")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be positive")
    waves = archive(args.archive) if args.archive else {}
    paper = targets()
    directory = args.out/"runs"
    args.out.mkdir(parents=True, exist_ok=False)
    directory.mkdir()
    exe = args.exe.resolve()
    with ThreadPoolExecutor(max_workers=min(len(paper),args.jobs)) as pool:
        rows = list(pool.map(lambda key:evaluate(exe,directory,key,paper[key],waves.get(key)),paper))
    report = dict(scope="Independent EON reconstruction of Kung 2014 Table 3 examples",
                  sha256=SHA256 if waves else None, limits=CLOSED_LIMITS, refinement=REFINEMENT,
                  drift_limit_ml=DRIFT, dt_us=[20,10], duration_s=12, rows=rows,
                  passed=sum(row["passed"] for row in rows), rounded=sum(row["rounded"] for row in rows),
                  refined=sum(row["refined"] for row in rows))
    (args.out/"closed.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n",encoding="utf8")
    print("Table 3  screen / printed / total:", report["passed"], report["rounded"], len(CLOSED_LIMITS)*12)
    print("Refinement and inventory:", report["refined"], "/ 12")
    for k in CLOSED_LIMITS:
        print(k, "max error:", "%.7g"%max(abs(r["signed_errors"][k]) for r in rows))
    if report["passed"] != len(CLOSED_LIMITS)*12 or report["refined"] != 12:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
