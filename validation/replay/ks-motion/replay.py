"""KS 2006a. Identify three effective force coefficients and run free closed loops."""
import csv
import json
import re
import subprocess
import sys
from itertools import product
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "results/ks-motion"
sys.path.insert(0, str(ROOT / "validation/val"))
from curves import calibrate, compare

VAL = ROOT / "validation/val"
OBS = yaml.safe_load((VAL / "readings.yaml").read_text())["ks_full"]
LIMIT = yaml.safe_load((VAL / "criteria.yaml").read_text())
TX, X = np.loadtxt(HERE.parent / "ventricles/kg.csv", delimiter=",", skiprows=1).T
TX, X = (TX - 315)/1247, (331 - X)*.03/664
TV, PV = calibrate(OBS["P_LV"])
# Fig. 12a, triangle series with dashed line P(la)', same crop as P_LV.
TA, PA = calibrate(dict(axis=OBS["P_LV"]["axis"], xy=[
    [124,544], [156,542], [187,540], [218,539], [248,537], [279,537],
    [310,538], [340,540], [370,542], [400,547], [432,546], [463,545],
    [494,544], [524,544], [555,544], [586,544], [616,544], [647,543],
    [676,541], [706,543]]))
FIT = [(.05, .115), (.255, .34), (.57, .85)]
TEST = [(.13, .24), (.35, .44), (.46, .55), (.925, .985)]
SOURCES = {"table": ROOT / "examples/ks_full.yaml",
           "simple_transfer": HERE.parent / "ks-followup/a_image_10000_full.yaml"}


def weak(lo, hi, modules, data=None):
    """Use a normalized raised cosine. Both w and w' vanish at the endpoints."""
    d = modules["Left"]
    t = np.linspace(lo, hi, 4001)
    omega = 2*np.pi/(hi-lo)
    z = omega*(t-lo)
    w, dw, ddw = 1-np.cos(z), omega*np.sin(z), omega**2*np.cos(z)

    def mean(y):
        return (y[0]/2 + y[1:-1].sum() + y[-1]/2)/(len(y)-1)

    def elastance(ch):
        m = modules[ch]
        u = (t-m["start"]) % 1
        a, b = m["rise"], m["fall"]
        return m["Ep"] + .5*m["Ea"]*np.where(u < a, 1-np.cos(np.pi*u/a),
            np.where(u < a+b, 1+np.cos(np.pi*(u-a)/b), 0))

    if data is None:
        if not max(TA[0], TV[0]) <= lo < hi <= min(TA[-1], TV[-1]):
            raise ValueError("no pressure extrapolation")
        x = np.interp(t, TX, X)
        dp = np.interp(t, TV, PV) - np.interp(t, TA, PA)
    else:
        x = np.interp(t, data["phase_s"], data["KG_m_Left"])
        dp = np.interp(t, data["phase_s"], data["P_LV"]-data["P_LA"])
    scale = 133.322*d["area"]
    inertia = mean(x*(d["mass"]*ddw-d["Kf"]*dw))
    row = np.array([mean(w*x), -mean(w*elastance("LA")), mean(w*elastance("LV"))])
    return row, scale*mean(w*dp)-inertia, scale


def identify(label, modules, diagnostics):
    fit = [weak(a, b, modules) for a, b in FIT]
    mat, rhs, scale = map(np.asarray, zip(*fit))
    coeff = np.linalg.solve(mat, rhs)
    if not np.all(np.isfinite(coeff) & (coeff > 0)):
        raise ValueError(f"non-positive force coefficient {coeff}")
    # Sensitivity to window-constant pressure and displacement offsets.
    # Integral of w' and w'' is zero, so such offsets leave inertia unchanged.
    corners = []
    for s in product([-1, 1], repeat=6):
        m = mat.copy()
        m[:, 0] += np.array(s[:3])*3*.03/664
        corners.append(np.linalg.solve(m, rhs + scale*2*np.array(s[3:])))
    corners = np.array(corners)
    for a, b in FIT+TEST:
        row, y, sc = weak(a, b, modules)
        diagnostics.append(dict(source=label, role="fit" if (a, b) in FIT else "test",
            start_s=a, end_s=b, KG_mm=1000*row[0], E_LA=-row[1], E_LV=row[2],
            net_force_N=y, residual_mm=1000*(row@coeff-y)/coeff[0]))
    p = dict(source=label, condition_scaled=np.linalg.cond(mat/np.linalg.norm(mat, axis=0)))
    for name, value, low, high in zip(["Ke", "Ksta", "Kstv", "ratio"],
            [*coeff, coeff[1]/coeff[2]], [*corners.min(0), min(corners[:,1]/corners[:,2])],
            [*corners.max(0), max(corners[:,1]/corners[:,2])]):
        p.update({name: value, name+"_low": low, name+"_high": high})
    return dict(zip(["Ke","Ksta","Kstv"], map(float, coeff))), p


def run(label, cfg, coeff, steps, symmetric, damping, failures):
    tag = f"{label}_{'both' if symmetric else 'left'}_{steps}_{damping}"
    cfg["steps_per_cycle"] = steps
    modules = {m["name"]: m for m in cfg["modules"]}
    for side in (["Left", "Right"] if symmetric else ["Left"]):
        modules[side].update(coeff)
        if damping != "published":
            ratio = {"subcritical": .1, "critical": 1.0}[damping]
            modules[side]["Kf"] = float(2*ratio*np.sqrt(modules[side]["mass"]*coeff["Ke"]))
    path = OUT / (tag+".yaml")
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    r = subprocess.run([ROOT/"build/eon-cardio0d", path, "--out", OUT],
                       text=True, capture_output=True)
    if r.returncode not in (0, 2):
        match = re.search(r"Invalid RK4 state at t=([0-9]+[.][0-9]+)", r.stderr)
        if not match:
            raise RuntimeError(tag + r.stderr)
        failures.append(dict(case=tag, Kf=modules["Left"]["Kf"], invalid_at_s=match[1]))
        return None
    status = json.loads(r.stdout)
    wave = path.with_suffix(".csv")
    y = np.genfromtxt(wave, names=True, delimiter=",")
    drift = status["volume_max_drift_ml"]
    if status["cycles"] != 11 or not drift < LIMIT["numerical"]["volume_drift_mL"] or (
            len(y) != steps or not all(np.isfinite(y[k]).all() for k in y.dtype.names)):
        raise ValueError(tag)
    err, residual = [], []
    for a,b in FIT+TEST:
        row, rhs, scale = weak(a,b,modules,y)
        err.append(abs(row @ [coeff[k] for k in ("Ke","Ksta","Kstv")] - rhs)/scale)
        if (a,b) in TEST:
            row, rhs, scale = weak(a,b,modules)
            residual.append(1000*abs(row @ [coeff[k] for k in ("Ke","Ksta","Kstv")] - rhs)/coeff["Ke"])
    x = 1000*y["KG_m_Left"]
    held = TX >= 1/steps
    for a, b in FIT:
        held &= (TX < a) | (TX > b)
    diff = np.interp(TX[held], y["phase_s"], x) - 1000*X[held]
    peaks = {k+"_max": max(y[k]) for k in ("P_LV","Q_AV","Q_MV","Q_PValve","Q_TV")}
    peaks["KG_left_min_mm"] = min(x)
    curves = []
    compare(tag, OBS, wave, curves, [])
    lim = LIMIT["literature"]
    return dict(case=tag, Kf=modules["Left"]["Kf"], max_window_residual_mm=max(residual), **peaks, peaks_in_limit=sum(
        100*abs(peaks[k]/ref-1) <= lim["peak_error_pct"] for k,ref in lim["ks_full"].items()),
        **{c["channel"]+"_nrmse_pct": c["nrmse_pct"] for c in curves},
        curves_in_limit=sum(c["nrmse_pct"] <= lim["curve_nrmse_pct"] for c in curves),
        KG_test_n=int(held.sum()), KG_test_rmse_mm=np.sqrt(np.mean(diff**2)),
        KG_atrial_mm=max(x[y["phase_s"] >= .92]), AV_net_ml=status["AV_ml_per_beat"],
        drift_ml=drift, weak_closure_mmhg=max(err), converged=status["converged"])


def save(name, rows, columns=None):
    with (OUT/(name+".csv")).open("w", newline="") as f:
        w = csv.DictWriter(f, columns or list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    diagnostics, fits, results, failures = [], [], [], []
    for label, path in SOURCES.items():
        cfg = yaml.safe_load(path.read_text())
        coeff, p = identify(label, {m["name"]: m for m in cfg["modules"]}, diagnostics)
        fits.append(p)
        for symmetric, steps, damping in product((True, False), (10000, 20000),
                                                 ("published", "subcritical", "critical")):
            result = run(label, yaml.safe_load(path.read_text()), coeff, steps, symmetric,
                         damping, failures)
            if result is not None:
                results.append(result)
    save("failures", failures, ("case","Kf","invalid_at_s"))
    save("coefficients", fits)
    save("windows", diagnostics)
    save("predictions", results)


if __name__ == "__main__":
    main()
