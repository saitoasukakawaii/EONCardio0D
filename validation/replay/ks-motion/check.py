"""Offline checks of KS motion evidence. Does not approve a calibrated model."""
import csv
import math
import sys
from itertools import product
from pathlib import Path

import yaml


def require(ok, label):
    if not ok:
        raise ValueError(label)


def check(directory):
    def read(stem, keys):
        rows = {}
        with (directory / (stem+".csv")).open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                key = tuple(row[k] for k in keys)
                require(key not in rows, key)
                for k,v in row.items():
                    if k not in {"source", "role", "case", "converged"}:
                        require(math.isfinite(float(v)), (key,k))
                rows[key] = row
        return rows

    limits = yaml.safe_load((Path(__file__).resolve().parents[2] / "val/criteria.yaml").read_text())
    lit = limits["literature"]
    fit = read("coefficients", ["source"])
    win = read("windows", ["source","start_s"])
    preds = read("predictions", ["case"])
    failures = read("failures", ["case"])
    require(not set(failures) & set(preds), "failure overlap")
    sources = ("table", "simple_transfer")
    require(set(fit) == {(s,) for s in sources}, "sources")
    require(len(win)==14 and len(preds)+len(failures)==24, "case coverage")
    for s in sources:
        p = fit[s,]
        for k in ("Ke", "Ksta", "Kstv", "ratio"):
            require(0 < float(p[k+"_low"]) <= float(p[k]) <= float(p[k+"_high"]), (s,k))
        require(math.isclose(float(p["ratio"]), float(p["Ksta"])/float(p["Kstv"])), s)
        prev = 0
        windows = sorted((r for (source,_),r in win.items() if source==s),
                         key=lambda r: float(r["start_s"]))
        require(len(windows)==7 and sum(r["role"]=="fit" for r in windows)==3, s)
        for w in windows:
            require(prev <= float(w["start_s"]) < float(w["end_s"]) <= 1, s)
            prev = float(w["end_s"])
            residual = float(w["KG_mm"]) - 1000*(
                float(w["net_force_N"]) + float(w["E_LA"])*float(p["Ksta"])
                - float(w["E_LV"])*float(p["Kstv"]))/float(p["Ke"])
            require(abs(residual-float(w["residual_mm"])) < 1e-8, w)
            require((w["role"]=="fit" and abs(residual)<1e-8) or w["role"]=="test", w)
        for side, n, damping in product(("both","left"), (10000,20000),
                                        ("published","subcritical","critical")):
            key = f"{s}_{side}_{n}_{damping}"
            if (key,) in failures:
                require(0 < float(failures[key,]["invalid_at_s"]) <= 11, key)
                continue
            row = preds[key,]
            require(0<=float(row["drift_ml"])<limits["numerical"]["volume_drift_mL"], key)
            a = sum(100*abs(float(row[k])/ref-1) <= lit["peak_error_pct"]
                    for k,ref in lit["ks_full"].items())
            b = sum(float(row[k+"_nrmse_pct"]) <= lit["curve_nrmse_pct"]
                    for k in ("P_LV","V_LV","Q_AV","PV_phase"))
            require(a==int(row["peaks_in_limit"]) and b==int(row["curves_in_limit"]), key)
            require(row["converged"] in {"True", "False"}, key)
    print("KS motion: 2 fits, 14 windows,", len(preds), "complete,", len(failures), "failed")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
