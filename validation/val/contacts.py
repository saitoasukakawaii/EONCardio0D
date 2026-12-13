"""VAL-05. Audit four valves at accepted steps and compare RK stage geometry."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]


def contact_stats(theta, speed, limit):
    # The C++ writer round-trips doubles with 17 significant digits. Projection
    # sets an exact bound. A leaflet inside the interval may move toward a stop.
    low, high = theta <= 0., theta >= limit
    toward = ((theta <= 1e-12) & (speed < -1e-9)) | ((theta >= limit-1e-12) & (speed > 1e-9))
    outward = (low & (speed < -1e-9)) | (high & (speed > 1e-9))
    arrivals = np.flatnonzero(~high[:-1] & high[1:])+1
    releases = np.flatnonzero(high[:-1] & ~high[1:])+1
    # Report tiny detachments separately, without discarding any actual impact.
    excursions = []
    for i in arrivals:
        j = np.searchsorted(releases, i)
        if j:
            excursions.append(float(limit - theta[releases[j-1]:i].min()))
    micro = [x for x in excursions if x < 1e-6]
    return dict(low_hits=int((~low[:-1] & low[1:]).sum()), high_hits=len(arrivals),
                outward=int(outward.sum()), approaching_inside=int((toward & ~outward).sum()),
                micro_returns=len(micro), max_micro_gap_rad=max(micro, default=0.))


def inspect(cfg, file, label):
    y = np.genfromtxt(file, delimiter=",", names=True)
    t = y["phase_s"]
    h = 60/cfg["hr"]/cfg["steps_per_cycle"]
    if len(t) != cfg["steps_per_cycle"] or not np.allclose(t, h*np.arange(1, len(t)+1), rtol=0, atol=1e-12):
        raise ValueError("unexpected time grid")
    if any(not np.isfinite(y[key]).all() for key in y.dtype.names):
        raise ValueError("nonfinite waveform")
    for b in cfg["modules"]:
        if b["type"] != "Leaflet":
            continue
        name = b["name"]
        dp = y["P_"+b["from"]] - y["P_"+b["to"]]
        q = y["Q_"+name]
        theta, speed = y["Theta_rad_"+name], y["Omega_rad_s_"+name]
        limit = math.radians(b["max_deg"])
        ratio = ((1-np.cos(theta))/(1-math.cos(math.radians(b["ref_deg"]))))**2
        expected = b["CQ"]*ratio*np.sign(dp)*np.sqrt(abs(dp))
        yield dict(case=file.stem, variant=label, valve=name, dt_s=h,
                   **contact_stats(theta, speed, limit),
                   angle_violation_rad=max(0., float(theta.max()-limit), float(-theta.min())),
                   closed_leak=float(np.max(abs(q[theta <= 0.]), initial=0.)),
                   adverse_flow=int((dp*q < -1e-10).sum()),
                   flow_law_max=float(abs(q-expected).max()), reverse_samples=int((q < -1e-6).sum()),
                   net_mL=float(y["Mean_Q_"+name].sum()*h),
                   min_Q=float(q.min()), max_Q=float(q.max()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--waves", required=True, type=Path)
    p.add_argument("--eon", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    for case in ("ks_full", "sharma"):
        cfg = yaml.safe_load((ROOT/"examples"/(case+".yaml")).read_text())
        rows.extend(inspect(cfg, args.waves/(case+".csv"), "end_step"))
        half = dict(cfg, steps_per_cycle=2*cfg["steps_per_cycle"])
        rows.extend(inspect(half, args.waves/(case+"_half_dt.csv"), "end_step_half_dt"))
        with tempfile.TemporaryDirectory() as tmp:
            for label, data in (("bounded", cfg), ("bounded_half_dt", half)):
                inp = Path(tmp)/(case+".yaml")
                data = dict(data, leaflet_contact="bounded")
                inp.write_text(yaml.safe_dump(data, sort_keys=False))
                r = subprocess.run([args.eon.resolve(), inp, "--out", tmp], capture_output=True, text=True)
                if r.returncode != 0 and not (case == "ks_full" and r.returncode == 2):
                    raise RuntimeError(r.stderr)
                report = json.loads(r.stdout)
                if report["leaflet_contact"] != "bounded" or report["cycles"] != cfg["max_cycles"]:
                    raise RuntimeError("wrong integration mode or beat")
                rows.extend(inspect(data, inp.with_suffix(".csv"), label))
    with (args.out/"contacts.csv").open("w", newline="") as stream:
        w = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
