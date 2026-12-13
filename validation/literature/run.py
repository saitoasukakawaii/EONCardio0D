#!/usr/bin/env python3
"""Run paper cases, separate beat-11 snapshots, extended runs and step checks."""
import argparse
import csv
import json
import math
import subprocess
import sys

import yaml
from collections import defaultdict
from pathlib import Path

from sharma_cases import scenarios

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def measure(path, report):
    data = defaultdict(list)
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            for key, value in row.items():
                data[key].append(float(value))
    dt = report["dt_s"]
    if not math.isclose(len(data["phase_s"])*dt, 1.):
        raise ValueError("Expected a one-second beat")
    flow = data["Q_AV"]
    net = report["AV_ml_per_beat"]
    if not math.isclose(math.fsum(data["Mean_Q_AV"])*dt, net, abs_tol=1e-9):
        raise ValueError("AV integral mismatch")
    if report["volume_max_drift_ml"] > 1e-7:
        raise ValueError("Unexpected volume drift")
    out = dict(beat=report["cycles"], dt_s=dt, periodic=report["converged"], norm=report["cycle_norm"],
               beat_error=report["beat_error"], worst=report.get("beat_error_channel", ""),
               drift_mL=report["volume_max_drift_ml"], AV_net_mL=net,
               AV_forward_mL=report["AV_forward_ml_per_beat"],
               AV_reverse_mL=report["AV_reverse_ml_per_beat"],
               pulmonic_net_mL=report["pulmonic_ml_per_beat"], CO_L_min=report["CO_L_min"],
               AV_endpoint_mL=dt*math.fsum(flow))
    for key in ("P_LV", "P_AO", "P_SA", "P_PA", "V_LV", "Q_AV", "Q_MV", "Q_PValve", "Q_TV"):
        out[key+"_min"] = min(data[key])
        out[key+"_max"] = max(data[key])
    for node in ("AO", "SA"):
        out["PP_"+node] = out["P_"+node+"_max"] - out["P_"+node+"_min"]
    out["dP_peak"] = max(p-a for p, a, q in zip(data["P_LV"], data["P_AO"], flow) if q > 0)
    out["KG_left_min_mm"] = 1000*min(data["KG_m_Left"]) if "KG_m_Left" in data else ""
    out["KG_left_max_mm"] = 1000*max(data["KG_m_Left"]) if "KG_m_Left" in data else ""
    # Restrict to a closed MV and AV, excluding KG coupling (moving boundary).
    # The plateaus are distinct from the momentary extrema during valve closure.
    for label, lo, hi in (("contraction", 0., .15), ("relaxation", .26, .55)):
        plateau = [v for t, v, a, m in zip(data["phase_s"], data["V_LV"], flow, data["Q_MV"])
                   if lo < t < hi and a == 0 and m == 0 and "KG_m_Left" not in data]
        out["V_iso_"+label] = math.fsum(plateau)/len(plateau) if plateau else ""
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eon", type=Path, default=ROOT/"build/eon-cardio0d")
    parser.add_argument("--out", type=Path, default=ROOT/"results/literature")
    parser.add_argument("--independent", action="store_true", help="also run scalar reference codes")
    args = parser.parse_args()
    inputs, waves = args.out/"inputs", args.out/"waves"
    inputs.mkdir(parents=True, exist_ok=True)
    waves.mkdir(exist_ok=True)
    cases = {name: yaml.safe_load((ROOT/"examples"/(name+".yaml")).read_text(encoding="utf-8"))
             for name in ("ks_simple", "ks_full", "sharma")}
    cases.update(scenarios(cases["sharma"]))
    for name in ("ks_simple", "ks_full"):
        cases[name+"_extended"] = dict(cases[name], max_cycles=60)
    for name in ("ks_simple", "ks_full", "sharma"):
        cfg = cases[name]
        cases[name+"_half_dt"] = dict(cfg, steps_per_cycle=2*cfg["steps_per_cycle"])

    cases["sharma_l2"] = dict(cases["sharma"], min_cycles=2, cycle_norm="relative_l2", tol=1e-2)
    rows = []
    for name, cfg in cases.items():
        inp = inputs/(name+".yaml")
        inp.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        result = subprocess.run([args.eon.resolve(), inp, "--out", waves],
                                capture_output=True, text=True)
        snapshot = name.startswith("ks_") and cfg["max_cycles"] == 11
        if result.returncode != 0 and not (snapshot and result.returncode == 2):
            raise RuntimeError(f"{name}: {result.stderr}")
        report = json.loads(result.stdout)
        if snapshot and report["cycles"] != 11:
            raise ValueError("The KS snapshot must be taken at beat 11")
        row = dict(case=name, **measure(waves/(name+".csv"), report))
        rows.append(row)
        print(f"{name:24} beat {row['beat']:2}  periodic={str(row['periodic']):5}  "
              f"AV={row['AV_net_mL']:8.4f} mL   PP={row['PP_AO']:8.4f} mmHg")
    with (args.out/"metrics.csv").open("w", newline="") as fp:
        writer = csv.DictWriter(fp, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(x, ".10g") if isinstance(x, float) else x
                             for k, x in row.items()})
    if args.independent:
        for script, names in [("check_ks", ["ks_simple", "ks_full"]), ("check_sharma", ["sharma"])]:
            with (args.out/(script+".txt")).open("w") as log:
                subprocess.run([sys.executable, HERE/(script+".py"), *[n+".csv" for n in names]],
                               cwd=waves, stdout=log, check=True)


if __name__ == "__main__":
    main()
