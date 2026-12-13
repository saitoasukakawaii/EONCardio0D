"""Calibrate only on the two simplified ventricular peak pressures, then freeze.

No tuning on dynamic, stenosis or regurgitation outcomes. Neither of the two
calibrated inputs is eligible for the original KS gates.
"""
import csv
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VAL = ROOT / "validation/val"
sys.path[:0] = [str(VAL), str(HERE.parent / "ks2006b")]
import compare as ks
import curves

EXE = ROOT / "build/eon-cardio0d"
OUT = ROOT / "results/ks-transfer"
PEAKS = {"a": np.array([117.4, 25.0]), "b": np.array([126.4, 26.8])}
# p.624 and Fig.9d (approximate RV), p.1974. The three flow values for
# Fig.5 exclude the ambiguous 712.1 mL/s assigned to tricuspid in the text.
BASIC_B = dict(LV_peak=126.4, RV_peak=26.8, AV_peak=983.4, MV_E=702.9, TV_E=631.7)
READINGS = yaml.safe_load((VAL / "readings.yaml").read_text())
LIMITS = yaml.safe_load((VAL / "criteria.yaml").read_text())["literature"]
CONFIG = ks.configure


def model(paper, case, ep, dx, n):
    if paper == "a":
        cfg = yaml.safe_load((ROOT / f"examples/ks_{case}.yaml").read_text())
    else:
        cfg, _ = CONFIG(case, "baseline")
        if case == "simple":
            # KS 2006b retains active atria. Only valve law changes (Eq. 7).
            for i, v in enumerate(cfg["modules"]):
                if v["type"] == "Leaflet":
                    v = {k: v[k] for k in ("name", "from", "to", "CQ")}
                    cfg["modules"][i] = dict(type="Orifice", **v)
    cfg["steps_per_cycle"] = n
    m = {v["name"]: v for v in cfg["modules"]}
    if dx is not None:
        dv, r = map(float, dx)
        cfg["title"] = f"KS 2006{paper} {case} - pressure calibration Ep {ep}"
        for name in ("LV", "RV"):
            v = m[name]
            v["Ea"] = v["Ep"] + v["Ea"] - ep
            v["Ep"] = ep
            v["Vinit"] += dv / 2
        m["PAT"]["R"] = .06 + r
    return cfg, m


def run(paper, case, ep, dx, tag, n, peaks_only=False):
    cfg, _ = model(paper, case, ep, dx, n)
    path = OUT / (tag + ".yaml")
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    p = subprocess.run([EXE, path, "--out", OUT], stdout=subprocess.PIPE)
    ks.need(p.returncode in (0, 2), tag)
    r = json.loads(p.stdout)
    ks.need(r["cycles"] == 11 and r["volume_max_drift_ml"] < 1e-7, tag)
    file = path.with_suffix(".csv")
    cols = ["P_LV", "P_RV"] if peaks_only else None
    y = np.loadtxt(file, delimiter=",", skiprows=1, usecols=None if cols is None else
                   [file.read_text().splitlines()[0].split(",").index(c) for c in cols])
    ks.need(len(y) == n and np.isfinite(y).all(), tag)
    if peaks_only:
        return np.max(y, axis=0)
    with file.open() as f:
        y = dict(zip(next(csv.reader(f)), y.T))
    ks.need(np.allclose(y["phase_s"], np.arange(1, n+1)/n, atol=1e-10, rtol=0), tag)
    s = dict(LV_peak=max(y["P_LV"]), RV_peak=max(y["P_RV"]), AV_peak=max(y["Q_AV"]),
             MV_E=max(y["Q_MV"][(y["phase_s"] >= .37) & (y["phase_s"] < .85)]),
             TV_E=max(y["Q_TV"][(y["phase_s"] >= .37) & (y["phase_s"] < .85)]),
             Vmax=max(y["V_LV"]), Vmin=min(y["V_LV"]), AV_net=r["AV_ml_per_beat"],
             drift=r["volume_max_drift_ml"], periodic=int(r["converged"]))
    if paper == "a":
        s["PV_peak_flow"] = max(y["Q_PValve"])
        if case == "full":
            s["KG_left_min_mm"] = min(y["KG_m_Left"])*1000
        errors = []
        key = "ks_" + case
        curves.compare(key, READINGS[key], file, errors, [])
        for e in errors:
            s[e["channel"]+"_nrmse_pct"] = e["nrmse_pct"]
        for key in LIMITS[key]:
            if key.endswith("_max"):
                s[key] = max(y[key[:-4]])
    return s


def estimate(paper, ep, history):
    # Four bounded Newton updates. Keep capillary resistance positive.
    x = np.array([50. if paper == "a" else -200., .07])
    steps = np.diag([3., .002])
    def peaks(z):
        return run(paper, "simple", ep, z, "temporary", 10000, True)
    for i in range(5):
        val = peaks(x)
        history.append([paper, ep, i, *x, *val])
        if max(abs(PEAKS[paper]-val)) < .005 or i == 4:
            break
        jac = np.column_stack([(peaks(x+h)-val)/max(h) for h in steps])
        x = np.clip(x + np.linalg.solve(jac, PEAKS[paper]-val),
                    [-160 if paper == "a" else -700, .001], [600, .35])
    return x


def save(name, header, data):
    with (OUT / name).open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split())
        w.writerows(data)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    history, tests, summary = [], [], []
    for paper in ("a", "b"):
        for ep in (.10, .07):
            x = estimate(paper, ep, history)
            print(paper, ep, history[-1], flush=True)
            for n in (10000, 20000):
                for case in (("simple","full") if paper == "a" else ("simple", *ks.TARGETS)):
                    tag = f"{paper}_{int(round(ep*100)):02d}_{n}"
                    if paper == "b" and case != "simple":
                        def configure(c, variation):
                            return model("b", c, ep, x, n)
                        with patch.object(ks, "configure", configure):
                            z = ks.measure(EXE, OUT, tag, case)
                        if case == "healthy":
                            onset = z["AV_onset"]
                        z["AV_advance"] = onset - z["AV_onset"]
                        ref = ks.TARGETS[case]
                        z["periodic"] = z["converged"]
                        z["drift"] = z["drift_ml"]
                    else:
                        z = run(paper, case, ep, x, tag+"_"+case, n)
                        ref = BASIC_B if paper == "b" else dict(LIMITS["ks_"+case])
                        if paper == "a":
                            if case == "simple":
                                ref["RV_peak"] = 25.
                            ref.update({k: 0. for k in z if k.endswith("_nrmse_pct")})
                            ref["periodic"] = 1
                    good = count = 0
                    for k, target in ref.items():
                        if k == "periodic":
                            tol = 0.
                        elif k.endswith("_nrmse_pct"):
                            tol = LIMITS["curve_nrmse_pct"]
                        elif k == "AV_advance":
                            tol = .01
                        else:
                            tol = abs(target) * (.05 if paper == "a" or k in
                                ("LV_peak","RV_peak","AO_ED","LV_ED") else .10)
                        fit = case == "simple" and k in ("LV_peak", "P_LV_max", "RV_peak")
                        ok = int(abs(z[k]-target) <= tol)
                        tests.append([tag, case, k, int(fit), target, z[k], tol, ok])
                        if not fit:
                            good += ok
                            count += 1
                    summary.append([tag, case, *x, z["LV_peak"], z["RV_peak"], z["AV_net"],
                                    z["drift"], z["periodic"], good, count])
    raw = run("b", "simple", .10, None, "b_table_simple", 10000)
    for k, t in BASIC_B.items():
        tol = t * (.05 if k.endswith("V_peak") and k != "AV_peak" else .10)
        tests.append(["b_table_simple", "simple", k, 0, t, raw[k], tol, int(abs(raw[k]-t)<=tol)])
    save("history.csv", "paper Ep iteration dV Rpcp LV RV", history)
    save("tests.csv", "tag case metric fit_target paper computed tolerance within", tests)
    save("summary.csv", "tag case dV Rpcp LV RV AV_net drift periodic other_within other_total", summary)
    for suffix in (".csv", ".yaml"):
        (OUT / ("temporary"+suffix)).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
