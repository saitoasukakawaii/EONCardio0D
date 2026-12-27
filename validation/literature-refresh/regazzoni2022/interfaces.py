"""Apply the power audit to the existing KS sign experiment on its original inputs."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
import tempfile

import yaml

from common import ROOT, check, write

REPO = ROOT.parents[2]
INPUTS = {"ks_full": (REPO/"examples/ks_full.yaml", 10000),
          "diagnostic": (REPO/"validation/replay/ks-motion/diagnostic.yaml", 20000)}


def maxima(path):
    fields = ("P_LV", "Q_AV", "Q_MV", "Q_PValve", "Q_TV")
    peaks = [-math.inf]*len(fields)
    low = math.inf
    with path.open(encoding="utf-8", newline="") as stream:
        r = csv.reader(stream)
        header = next(r)
        indices = [header.index(k) for k in fields]
        wall = header.index("KG_m_Left")
        for row in r:
            low = min(low, float(row[wall]))
            for j, i in enumerate(indices):
                peaks[j] = max(peaks[j], float(row[i]))
    return dict({k+"_max": v for k, v in zip(fields, peaks)}, KG_left_min_mm=1000*low)


def compare(exe, opposite, out):
    criteria = yaml.safe_load((REPO/"validation/val/criteria.yaml").read_text())["literature"]
    target = criteria["ks_full"]
    records, measurements = [], []
    for name, (path, base) in INPUTS.items():
        for sign, solver in (("production", exe), ("opposite", opposite)):
            for scale, limit in ((1, 11), (2, 11), (4, 11), (1, 120)):
                steps = base*scale
                with tempfile.TemporaryDirectory() as tmp:
                    p = subprocess.run([solver, path, "--out", tmp, "--energy",
                                        "--steps", str(steps), "--cycles", str(limit)],
                                       text=True, capture_output=True)
                    check(p.returncode in (0, 2), p.stderr)
                    report = json.loads(p.stdout)
                    check((p.returncode == 0) == report["converged"], "exit status")
                    check(limit != 11 or report["cycles"] == 11, "window changed")
                    values = maxima(Path(tmp)/(path.stem+".csv"))
                e = report["energy"]
                check(e["evaluations"] == 4*steps and len(e["diaphragms"]) == 2, "coverage")
                head = dict(case=name, sign=sign, steps=steps, limit=limit)
                count = 0
                for k, value in values.items():
                    delta_pct = 100*(value/target[k]-1)
                    passes = abs(delta_pct) <= criteria["peak_error_pct"]
                    count += passes
                    measurements.append(dict(**head, field=k, target=target[k], computed=value,
                                             error_pct=delta_pct, within_original_limit=int(passes)))
                sides = {}
                for side in e["diaphragms"]:
                    fluid, pressure = side["fluid_sweep_j"], side["pressure_force_j"]
                    sides[side["diaphragm"]+"_fluid_J"] = fluid
                    sides[side["diaphragm"]+"_pressure_J"] = pressure
                    direction = 1 if sign == "production" else -1
                    check(abs(fluid-direction*pressure) < 1.e-11, "pressure work")
                records.append(dict(**head, cycles=report["cycles"], periodic=int(report["converged"]),
                                    beat_error=report["beat_error"], peaks=count,
                                    AV_net_ml=report["AV_ml_per_beat"], **sides,
                                    raw_J=e["balance_error_j"], interface_J=e["interface_j"],
                                    accounted_J=e["accounted_error_j"], stage_W=e["max_stage_error_w"],
                                    max_cumulative_J=e["max_cumulative_error_j"],
                                    damping_J=e["damping_loss_j"], tissue_J=e["tissue_j"]))
                print(name, sign, steps, report["cycles"], count, e["interface_j"],
                      e["accounted_error_j"], flush=True)
    write(out/"interfaces.csv", records)
    write(out/"peaks.csv", measurements)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("opposite", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"ks")
    args = parser.parse_args()
    compare(args.exe.resolve(), args.opposite.resolve(), args.out)
