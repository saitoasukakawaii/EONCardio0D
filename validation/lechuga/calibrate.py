"""Fit digitized clinical lines only. No model dashes or Fig. 6 in this objective."""
import argparse
import csv
import ctypes as ct
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
import yaml

HERE = Path(__file__).resolve().parent
# Table 1: HR, CO in L/min, PAWP, mPAP (reported for comparison only).
DATA = {4: (60, 4.8, 11, 40), 11: (59, 5.8, 20, 32),
        20: (76, 4.5, 16, 32), 23: (88, 6., 8, 18)}
THETA = "Rtv Rpa Rpc Rpv Cpa Emax Emin tmax tmin".split()


def traces(subject, prefix):
    with (HERE / "figure4.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if int(r["subject"]) == subject]
    out = []
    for channel in ("pap", "q"):
        points = np.array([(float(r["phase"]), float(r["value"])) for r in rows
                           if r["trace"] == prefix + "_" + channel])
        if len(points) < 10 or not np.all(np.diff(points[:, 0]) > 0):
            raise ValueError("Missing or unordered waveform")
        out.append(points.T)
    return out


def observations(subject):
    lines = traces(subject, "clinical")
    u = np.linspace(max(x[0] for x, _ in lines), min(x[-1] for x, _ in lines), 200)
    values = np.array([np.interp(u, x, y) for x, y in lines])
    p, q = [y for _, y in lines]
    return u, values, np.array([min(p), max(p), max(q)])


def baseline(subject, extrema, rap):
    hr, co, wedge, _ = DATA[subject]
    pd, ps, _ = extrema
    T, flow = 60/hr, co*1000/60
    # RAP and initial volumes are NOT tabulated. Use a declared common RAP
    # and EF=0.5 to set the starting point, not the published PV results.
    sv, la, pa = T*flow, min(wedge, pd), (2*pd+ps)/3
    grad = pa-la
    pc, pv = pa-0.3*grad, pa-0.6*grad
    x0 = np.array([(rap-2)/flow, .3*grad/flow, .3*grad/flow, .4*grad/flow,
                   .23*sv/pa, (ps+.5)/sv, 2/(2*sv), .2*T, .5*T])
    fixed = np.array([T, rap, la, .5/flow, .49*sv/pc, .28*sv/pv, 2*sv, pa, pc, pv])
    return x0, fixed


def config(subject, x, f):
    rt, ra, rc, rv, ca, hi, lo, a, b = map(float, x)
    T, rap, lap, rp, cc, cv, edv, pa, pc, pv = map(float, f)
    modules = [dict(type="Pressure", name="RA", P=rap),
               dict(type="Valve", name="TV", R=rt, **{"from": "RA", "to": "RV"}),
               dict(type="Chamber", name="RV", Ep=lo, Ea=hi-lo, V0=0, Vinit=edv,
                    activation="cosine", start=0, rise=a, fall=b-a),
               dict(type="Valve", name="PValve", R=rp, **{"from": "RV", "to": "PA"})]
    for inlet, outlet, R, C, fraction, pressure in [
            ("PA", "PC", ra, ca, .23, pa), ("PC", "PV", rc, cc, .49, pc),
            ("PV", "LA", rv, cv, .28, pv)]:
        v0 = fraction*edv/2
        modules.append(dict(type="RC", name=inlet+"_out", R=R, C=C, V0=v0,
                            Vinit=v0+C*pressure, **{"from": inlet, "to": outlet}))
    modules.append(dict(type="Pressure", name="LA", P=lap))
    return dict(title=f"Lechuga et al. (2026) - Fig. 4 #{subject} (digitized refit)",
                hr=DATA[subject][0], integrator="rk4", steps_per_cycle=20000,
                min_cycles=40, max_cycles=40, tol=1e-5, modules=modules)


def objective(y, phase, target, peaks):
    # Eq. 6. Interpolate the simulated last beat to clinical phases only.
    grid = np.arange(1, y.shape[1]+1)/y.shape[1]
    fitted = np.array([np.interp(phase, grid, row) for row in y])
    dyn = (fitted-target)/peaks[1:, None]/np.sqrt(len(phase))
    static = np.array([min(y[0]), max(y[0]), max(y[1])])/peaks-1
    return np.r_[dyn.ravel(), np.sqrt(2.)*static]


def fit(task):
    subject, args = task
    phase, clinical, peaks = observations(subject)
    x0, f = baseline(subject, peaks, args.rap)
    T = f[0]
    # Optimize dimensionless fractions of Table 2 to condition the Jacobian.
    lower = np.r_[np.full(7, .01), .05*T/x0[7], .35*T/x0[8]]
    upper = np.r_[np.full(7, 6.), .35*T/x0[7], .70*T/x0[8]]
    cvec = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS")
    predict = ct.CDLL(str(args.lib.resolve())).predict
    predict.argtypes, predict.restype = [cvec, cvec, ct.c_int, cvec], None
    y = np.empty((2, args.steps))

    def residual(scale):
        x = x0*scale
        predict(x, f, args.steps, y)
        return objective(y, phase, clinical, peaks)

    rng = np.random.default_rng(70102+subject)
    trials = []
    for k in range(args.starts):
        guess = rng.uniform(.75, 1.25, len(x0))
        fit = least_squares(residual, guess, bounds=(lower, upper), method="trf",
                            max_nfev=160, ftol=1e-7, xtol=1e-7, gtol=1e-7)
        x = fit.x*x0
        if x[5] <= x[6] or x[7] >= x[8] or not np.isfinite(fit.cost):
            raise ValueError("Invalid fitted elastance")
        trials.append([subject, k+1, fit.status, fit.nfev, 2*fit.cost, *x])
    best = min(trials, key=lambda row: row[4])
    cfg = config(subject, best[5:], f)
    path = args.output / f"ph{subject}.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    print(subject, "minimum J", best[4], "start", best[1], flush=True)
    return trials


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--lib", type=Path, required=True)
    p.add_argument("--starts", type=int, default=20)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--steps", type=int, default=400)
    p.add_argument("--rap", type=float, default=6.)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.rap <= 2 or args.steps < 200 or args.starts < 1:
        p.error("Need RAP > 2, steps >= 200 and at least one start")
    args.output.mkdir(exist_ok=True, parents=True)
    with ProcessPoolExecutor(args.workers) as pool, (args.output / "starts.csv").open("w", newline="") as file:
        w = csv.writer(file, lineterminator="\n")
        w.writerow(["subject", "start", "status", "nfev", "J", *THETA])
        for trials in pool.map(fit, [(i, args) for i in DATA]):
            w.writerows(trials)
