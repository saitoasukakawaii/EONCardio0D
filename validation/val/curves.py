"""VAL-07. Compare sparse, calibrated paper readings without time alignment or fitting."""
import argparse
import csv
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent


def calibrate(item):
    left, right, xmin, xmax, bottom, top, ymin, ymax = item["axis"]
    x, y = np.asarray(item["xy"], dtype=float).T
    return (xmin + (x-left)*(xmax-xmin)/(right-left),
            ymin + (y-bottom)*(ymax-ymin)/(top-bottom))


def stats(case, channel, distances, span):
    rmse = float(np.sqrt(np.mean(distances**2)))
    return dict(case=case, channel=channel, n=len(distances), rmse=rmse,
                max_abs=float(np.max(abs(distances))), nrmse_pct=100*rmse/span)


def compare(case, items, file, out, points):
    data = np.genfromtxt(file, delimiter=",", names=True, usecols=("phase_s","P_LV","V_LV","Q_AV"))
    t = data["phase_s"]
    if not np.allclose(t, np.arange(1, len(t)+1)/len(t), rtol=0, atol=1e-12):
        raise ValueError("Expected one second with uniform sampling")
    series = {}
    for key, item in items.items():
        x, ref = calibrate(item)
        if key == "PV":
            # Distance from each published point to the sampled loop. The
            # scales are the displayed axis spans (140 mL and 180 mmHg).
            v, p = data["V_LV"], data["P_LV"]
            distance = []
            for a, b in zip(x, ref):
                gap = np.hypot((v-a)/140, (p-b)/180)
                i = gap.argmin()
                distance.append(gap[i])
                points.append((case, key, "", a, b, v[i], p[i]))
            out.append(stats(case, "PV_nearest", np.array(distance), 1))
        else:
            if min(x) < t[0] or max(x) > t[-1] or not np.all(np.diff(x)>0):
                raise ValueError("Reading phase outside sampled interval or unordered")
            sim = np.interp(x, t, data[key])
            series[key] = (x, ref)
            out.append(stats(case, key, sim-ref, np.ptp(ref)))
            points.extend((case, key, a, "", b, "", c) for a,b,c in zip(x,ref,sim))
    if "P_LV" in series:
        # Reconstruct paired PV landmarks only within the shared time range.
        x, p = series["P_LV"]
        u, v = series["V_LV"]
        ok = (x >= u[0]) & (x <= u[-1])
        x, p = x[ok], p[ok]
        v = np.interp(x, u, v)
        a, b = np.interp(x, t, data["V_LV"]), np.interp(x, t, data["P_LV"])
        d = np.hypot((a-v)/np.ptp(v), (b-p)/np.ptp(p))
        out.append(stats(case, "PV_phase", d, 1))
        points.extend((case, "PV_phase", *row) for row in zip(x,v,p,a,b))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--waves", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    out, points = [], []
    for case, items in yaml.safe_load((HERE/"readings.yaml").read_text()).items():
        compare(case, items, args.waves/(case+".csv"), out, points)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out/"curves.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, list(out[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    with (args.out/"landmarks.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["case","channel","phase_s","paper_V","paper_value","sim_V","sim_value"])
        for row in points:
            w.writerow([format(x, ".7g") if isinstance(x, (float,np.floating)) else x for x in row])


if __name__ == "__main__":
    main()
