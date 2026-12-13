"""Open-loop equation tests live in check.py. This script exercises the whole 0D loop."""
import argparse
import copy
import csv
import json
from math import exp, isfinite
from pathlib import Path
import subprocess
from statistics import fmean
import yaml

from check import EXAMPLE, NAMES, hill, expected_pressure, require


def exercise(exe, out, data, label):
    cfg = copy.deepcopy(data)
    modules = {m["name"]: m for m in cfg["modules"]}
    chambers = {n: modules[n] for n in NAMES}
    heart = modules["Heart"]
    if label == "old_table":
        modules["LA"]["muAV"], modules["RA"]["muAV"] = .05, .033
    if label == "no_av_plane":
        modules["LA"]["muAV"] = modules["RA"]["muAV"] = 0.
    if label == "no_pericardium":
        heart["Kpc"] = 0.
    if label == "rigid_septa":
        for c in chambers.values():
            c["kappa"] *= 1.e7
    if label == "half_step":
        cfg["steps_per_cycle"] *= 2
    if label == "no_source_resistance":
        for c in chambers.values():
            c["Ks"] = 0.
    path = out / (label+".yaml")
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    proc = subprocess.run([exe, path, "--out", out], text=True, stdout=subprocess.PIPE)
    require(proc.returncode == 0, f"{label}: {proc.stdout}")
    summary = json.loads(proc.stdout)
    require(summary["converged"] and summary["volume_max_drift_ml"] < 1.e-7, label)
    with path.with_suffix(".csv").open() as f:
        y = {k: list(map(float, col)) for k, *col in zip(*csv.reader(f))}
    n = cfg["steps_per_cycle"]
    T = 60/cfg["hr"]
    require(len(y["phase_s"]) == n and all(isfinite(x) for col in y.values() for x in col), label)
    for key in ("AV", "MV", "TV", "PValve"):
        opening = y["Zeta_"+key]
        require(0 <= min(opening) < .01 and .5 < max(opening) <= 1, label+" "+key)
    pairs = {"LA": ("pulmonary_return","MV"), "LV": ("MV","AV"),
             "RA": ("return","TV"), "RV": ("TV","PValve")}
    pulse = {c: hill(chambers[c], T) for c in NAMES}
    err, balance = 0., 0.
    for i, t in enumerate(y["phase_s"]):
        v = {c: y["V_"+c][i] for c in NAMES}
        outflow = {c: y["Q_"+b][i] - y["Q_"+a][i] for c, (a,b) in pairs.items()}
        efw = {c: f(t) for c, f in pulse.items()}
        p = expected_pressure(heart, chambers, efw, v, outflow)
        pc = heart["Kpc"]*exp((sum(v.values())+heart["Vextra"]-heart["Vpc0"])/heart["Phi"])
        err = max(err, abs(y["Ppc_Heart"][i]-pc), *(abs(y["P_"+c][i]-p[c]) for c in NAMES))
        if i:
            for c,(a,b) in pairs.items():
                exchange = (y["Mean_Q_"+a][i]-y["Mean_Q_"+b][i])*T/n
                balance = max(balance, abs(v[c]-y["V_"+c][i-1]-exchange))
    require(err < 1.e-7 and balance < 1.e-9, f"{label} {err} {balance}")
    m = dict(case=label, cycles=summary["cycles"], CO=summary["CO_L_min"],
             net_AV=summary["AV_ml_per_beat"], net_PV=summary["pulmonic_ml_per_beat"],
             mean_SA=fmean(y["P_SA"]), mean_PA=fmean(y["P_PA"]),
             mean_LA=fmean(y["P_LA"]), mean_RA=fmean(y["P_RA"]),
             peak_Ppc=max(y["Ppc_Heart"]), peak_return=max(y["Q_return"]))
    for c in NAMES:
        vol = y["V_"+c]
        m["max_"+c] = max(vol)
        if c.endswith("V"):
            m["EF_"+c] = 1-min(vol)/max(vol)
    m.update(max_pressure_error=err, max_step_balance=balance,
             drift=summary["volume_max_drift_ml"], beat_error=summary["beat_error"])
    print("SUMMARY", json.dumps({k: round(v, 9) if isinstance(v,float) and abs(v)>1e-7 else v
                                for k,v in m.items()}), flush=True)
    return m,y


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    source = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    reference = None
    with (args.out/"comparison.csv").open("w", newline="") as f:
        for label in ("corrected", "half_step", "old_table", "no_av_plane",
                      "no_pericardium", "rigid_septa", "no_source_resistance"):
            row, y = exercise(args.exe.resolve(), args.out, source, label)
            if reference is None:
                writer = csv.DictWriter(f, list(row))
                writer.writeheader()
                reference = y
            writer.writerow(row)
            if label == "half_step":
                # Both traces use right endpoints. Compare the same phases.
                mae = {key: fmean(abs(a-b) for a,b in zip(reference[key],y[key][1::2]))
                       for key in ("P_LV","V_LV","P_RV","V_RV","Q_AV","Q_PValve")}
                print("PHASE_MAE", json.dumps(mae))
                for k in mae:
                    require(mae[k] < (1. if k.startswith("Q") else .1), "Step discrepancy "+k)


if __name__ == "__main__":
    main()
