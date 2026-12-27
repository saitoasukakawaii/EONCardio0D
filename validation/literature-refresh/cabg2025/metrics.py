"""Recalculate Eqs. (1)-(2) on digitized data, separately for Figs. 10 and 13."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import random
import subprocess

from common import ROOT, T, check, curve, read, within, write

# Preserve display precision, in figure order. No 0D numerical labels in Fig. 13.
FIG10 = {
    "proximal": {0: "0.96 1.3 3.2 0.44", 50: "0.85 0.95 2.6 0.52",
                 75: "0.48 0.48 1.4 0.96", 90: "0.048 5.6 1.2 1.2"},
    "distal": {0: "0.96 1.3 3.2 0.43", 50: "0.85 0.98 2.7 0.51",
               75: "0.48 0.22 1.4 0.94", 90: "0.048 0.93 1.4 0.99"},
}
KEYS = ("mean_ml_s", "pulsatility_index", "diastolic_systolic_ratio",
        "diastolic_filling_pct", "diastolic_resistance_index")
LABELS = (*KEYS[:3], KEYS[4])


def reference(t, p, q, split):
    # Integrate a + b*x over clipped fractions of each interval.
    # The integral of |q| through a sign change follows from q|q|/2.
    def phase(lo, hi):
        pressure, volume, absolute = [], [], []
        for i in range(1, len(t)):
            start, end = t[i-1], t[i]
            if end <= lo or start >= hi:
                continue
            dt = end-start
            a, b = max(0., (lo-start)/dt), min(1., (hi-start)/dt)
            dp, dq = p[i]-p[i-1], q[i]-q[i-1]
            pressure.append(dt*(b-a)*(p[i-1]+.5*(a+b)*dp))
            vol = dt*(b-a)*(q[i-1]+.5*(a+b)*dq)
            volume.append(vol)
            u, v = q[i-1]+dq*a, q[i-1]+dq*b
            if u*v < 0:
                absolute.append(.5*dt*(v*abs(v)-u*abs(u))/dq)
            else:
                absolute.append(abs(vol))
        return math.fsum(pressure)/(hi-lo), math.fsum(volume), math.fsum(absolute)
    ps, ns, vs = phase(t[0], split)
    pd, nd, vd = phase(split, t[-1])
    mean = (ns+nd)/(t[-1]-t[0])
    return (mean, (max(q)-min(q))/mean, vd/vs, 100/(1+vs/vd),
            (pd/ps)*((t[-1]-split)/(split-t[0]))/(vd/vs))


def phases(exe, t, p, q, split):
    check(len(t) == len(p) == len(q) and all(b > a for a, b in zip(t, t[1:])), "alignment")
    text = io.StringIO()
    # Send LF bytes directly. Windows text pipes can translate CSV CRLF twice.
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(("t", "p", "q"))
    writer.writerows(zip(t, p, q))
    proc = subprocess.run([exe, "phases", "t", "p", "q", "--split", str(split)],
                          input=text.getvalue().encode("ascii"), capture_output=True, timeout=30)
    check(proc.returncode == 0, proc.stderr.decode(errors="replace"))
    out = json.loads(proc.stdout)
    check(out["points"] == len(t) and not out["repeated_intervals"], "trace coverage")
    expected = reference(t, p, q, split)
    err = max(abs(out[k]-v)/max(1., abs(v)) for k, v in zip(KEYS, expected))
    check(err < 1e-10, f"integration {err}")
    return out, err


def join(pressure, flow):
    pt, p = pressure
    qt, q = flow
    end = min(pt[-1], qt[-1])
    t = sorted(set(x for x in (*pt, *qt) if x <= end))
    return t, [within(pt, p, x) for x in t], [within(qt, q, x) for x in t]


def close(pair):
    t, y = pair
    check(0 < T-t[-1] < .002, "period gap")
    return (*t, T), (*y, y[0])


def measurement(exe, folder, dest):
    observed, labels, sensitivity = [], [], []
    for axis in read(folder/"q_axes.csv"):
        panel, level = axis["panel"], int(axis["reduction"])
        split = float(axis["split_s"])
        pressure = curve(folder/("pressure_zero.csv" if panel == "zero" else "pressure_multi.csv"))
        flow = curve(folder/f"{panel}_{level}.csv")
        t, p, q = join(pressure, flow)
        result, delta = phases(exe, t, p, q, split)
        s, d = result["systole"], result["diastole"]
        detail = dict(panel=panel, reduction=level, split_s=split, duration_s=t[-1],
                      points=len(t), min_ml_s=min(q), max_ml_s=max(q),
                      ps_mmhg=s["mean_pressure_mmhg"], pd_mmhg=d["mean_pressure_mmhg"],
                      vs_ml=s["absolute_ml"], vd_ml=d["absolute_ml"],
                      reverse_ml=s["reverse_ml"]+d["reverse_ml"], max_scaled_error=delta)
        detail.update({k: result[k] for k in KEYS})
        observed.append(detail)
        if panel in FIG10:
            printed = FIG10[panel][level].split()
            ratio = float(printed[2])*float(printed[3])*split/(t[-1]-split)
            check(len(LABELS) == len(printed) == 4, "Figure 10 labels")
            for key, string in zip(LABELS, printed):
                unit = .5*10**-len(string.split(".")[1])
                target = float(string)
                err = abs(result[key]-target)
                labels.append(dict(panel=panel, reduction=level, metric=key,
                                   figure_10=string, calculated=result[key],
                                   relative=(result[key]-target)/target, last_unit_half=unit,
                                   printed=int(err <= unit), engineering=int(err <= max(unit, .05*target)),
                                   pd_ps_implied=ratio if key == KEYS[4] else "",
                                   pd_ps_assumed=detail["pd_mmhg"]/detail["ps_mmhg"] if key == KEYS[4] else ""))
        for mode, shift in (("earlier", -.01), ("later", .01), ("periodic", 0.)):
            data = join(close(pressure), close(flow)) if mode == "periodic" else (t, p, q)
            alt, err = phases(exe, *data, split+shift)
            sensitivity.append(dict(panel=panel, reduction=level, assumption=mode,
                                    split_s=split+shift, duration_s=alt["duration_s"],
                                    max_scaled_error=err, **{k: alt[k] for k in KEYS}))
    write(dest/"observed.csv", observed)
    write(dest/"fig10.csv", labels)
    write(dest/"sensitivity.csv", sensitivity)
    for k in LABELS:
        subset = [a for a in labels if a["metric"] == k]
        print(k, *(sum(a[field] for a in subset) for field in ("printed", "engineering")),
              "of", len(subset))
    return observed


def random_check(exe, count):
    rng = random.Random(202501)
    worst = 0.
    for _ in range(count):
        n = rng.randint(3, 128)
        t = [rng.uniform(-10., 4.)]
        for i in range(n-1):
            t.append(t[-1]+10**rng.uniform(-6., .5))
        q = [rng.uniform(-3., 6.) for x in t]
        p = [rng.uniform(30., 150.) for x in t]
        split = t[0]+rng.uniform(.01, .99)*(t[-1]-t[0])
        _, err = phases(exe, t, p, q, split)
        worst = max(worst, err)
    return worst


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", required=True, type=Path)
    parser.add_argument("--in-dir", type=Path, default=ROOT/"figure")
    parser.add_argument("--out", type=Path, default=ROOT/"metrics")
    parser.add_argument("--random", type=int, default=0)
    args = parser.parse_args()
    exe = args.trace.resolve()
    measurement(exe, args.in_dir, args.out)
    if args.random:
        print(args.random, "irregular grids, worst scaled difference", random_check(exe, args.random))


if __name__ == "__main__":
    main()
