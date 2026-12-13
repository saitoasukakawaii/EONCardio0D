"""Compare native EON with separate area panel and analytic pressure integration."""
import csv
from math import exp, isfinite
from pathlib import Path
from statistics import mean
import sys


def evolution(p0, p1, dt, z, kvo, kvc):
    # Exact solution of Eqs. 6–7 on a linearly interpolated gradient.
    # Split at zero to integrate the opening and closing phases separately.
    if p0*p1 < 0:
        cut = dt*p0/(p0-p1)
        mid = evolution(p0, 0, cut, z, kvo, kvc)
        return evolution(0, p1, dt-cut, mid, kvo, kvc)
    impulse = .5*(p0+p1)*dt*1333.22
    if impulse >= 0:
        return 1-(1-z)*exp(-impulse*kvo)
    return z*exp(impulse*kvc)


def analytic(bias_px):
    z = 0
    states = [z]
    for i in range(1, n):
        b = bias_px / pixels_per_mmhg
        z = evolution(p[i-1]+b, p[i]+b, time[i]-time[i-1], z, ko, kc)
        states.append(z*amax)
    return states


def vec(key):
    seq = [float(r[key]) for r in rows]
    if not all(map(isfinite, seq)):
        raise ValueError(f"Invalid {key}")
    return seq


def diff(x, y):
    return [abs(a-b) for a, b in zip(x, y)]


def feature(low, high, which):
    idx = [i for i, x in enumerate(pixel) if low <= x <= high]
    a, b = (which(idx, key=seq.__getitem__) for seq in (ref, sim))
    print("FEATURE", case, which.__name__, low, high, "plot", ref[a],
          "eon", round(sim[b], 6), "time_error_ms", round(1000*(time[b]-time[a]), 4))


# Frozen before simulation. Same area MAE / Amax tolerance as the aortic test.
specs = {"PV": (168, 7.1, .02, .02, 41.), "PV_PH": (159, 7.1, .02, .02, 41.),
         "MV": (189, 7.7, .03, .04, 49.), "MV_MS": (191, 2.31, .03, .04, 49.)}
outdir = Path(sys.argv[1])
with (outdir / "replay.csv").open() as f:
    all_rows = list(csv.DictReader(f))

ok = True
with (outdir / "metrics.csv").open("w", newline="") as f:
    out = csv.writer(f)
    out.writerow(["case", "n", "obs_peak_cm2", "eon_peak_cm2", "mae_cm2", "max_error_cm2",
                  "mae_over_amax", "max_step_change_cm2", "max_solver_error_cm2",
                  "nmae_dp_minus_half_px", "nmae_dp_plus_half_px"])
    for case, (n, amax, ko, kc, pixels_per_mmhg) in specs.items():
        rows = [r for r in all_rows if r["case"] == case]
        if len(rows) != n:
            raise ValueError("Missing samples")
        time, pixel, p = map(vec, ["time_s", "pixel", "dp_mmHg"])
        ref, coarse, sim = map(vec, ["observed_cm2", "eon64_cm2", "eon128_cm2"])
        err = diff(ref, sim)
        nmae = mean(err)/amax
        refinement = max(diff(coarse, sim))
        solver = max(diff(analytic(0), sim))
        sensitivity = [mean(diff(ref, analytic(b)))/amax for b in (-.5, .5)]
        report = [case, str(n)] + [f"{v:.8g}" for v in
                 (max(ref), max(sim), mean(err), max(err), nmae, refinement, solver, *sensitivity)]
        out.writerow(report)
        print("RESULT", ",".join(report))
        ok &= nmae <= .05 and max(refinement, solver) <= 1e-4
        if case == "PV_PH":
            feature(1270, 1320, min)  # mid-systolic notch
            feature(1330, 1480, max)  # secondary opening
        if case == "MV":
            feature(740, 810, min)  # first partial closure
            feature(865, 905, min)  # before second opening
            feature(910, 970, max)  # late reopening
if not ok:
    sys.exit("Area or numerical threshold exceeded")
