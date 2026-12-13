"""Native RK4 checks of archived Eq.6 optimizers, before consulting Fig.6."""
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "validation/lechuga"
sys.path.insert(0, str(SRC))
import calibrate as fit

OUT = ROOT / "results/lechuga-profile"
EXE = ROOT / "build/eon-cardio0d"


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save(path, rows):
    with (OUT / path).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def run(task):
    r, factor = task
    s = int(r["subject"])
    obs = fit.observations(s)
    _, f = fit.baseline(s, obs[-1], 6.)
    x = [float(r[k]) for k in fit.THETA]
    x[0] *= factor
    cfg = fit.config(s, x, f)
    tag = f"ph{s}_start{r['start']}_factor{factor}"
    cfg["title"] = "Lechuga clinical fit "+tag
    path = OUT / (tag+".yaml")
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    result = subprocess.run([EXE, path, "--out", OUT], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(tag+result.stderr)
    meta = json.loads(result.stdout)
    if not (meta["cycles"] == 40 and meta["converged"] and meta["volume_max_drift_ml"]<1e-7):
        raise ValueError(tag)
    file = path.with_suffix(".csv")
    with file.open() as handle:
        keys = next(csv.reader(handle))
    cols = ["phase_s", "P_PA", "Q_PValve", "V_RV", "Q_TV"]
    t, p, q, v, qt = np.loadtxt(file, delimiter=",", skiprows=1,
                                 usecols=[keys.index(k) for k in cols]).T
    if not (len(t) == 20000 and min(q)>=0 and min(qt)>=0 and
            np.allclose(t, f[0]*np.arange(1,20001)/20000, atol=1e-12, rtol=0)):
        raise ValueError(tag+" mesh/flow")
    J = np.sum(fit.objective(np.array([p,q]), *obs)**2)
    edv, esv, sv = max(v), min(v), np.ptp(v)
    if not np.isfinite(J) or abs(sv-meta["pulmonic_ml_per_beat"])>.001:
        raise ValueError(tag+" ejected volume")
    return dict(subject=s, start=int(r["start"]), tv_factor=factor, J_EON=J,
                Rtv=x[0], Emin=x[6], relaxation_times=(f[0]-x[8])*x[6]/x[0],
                TV_peak=max(qt), EDV=edv, ESV=esv, SV=sv, CO=sv*cfg["hr"]/1000,
                balance=meta["volume_max_drift_ml"])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = read(SRC/"cases/starts.csv")
    groups = {s:[r for r in data if int(r["subject"])==s] for s in fit.DATA}
    if len(data)!=80 or any({int(z["start"]) for z in g}!=set(range(1,21))
                             for g in groups.values()):
        raise ValueError("Archived starts")
    anchor = min(groups[20], key=lambda r:float(r["J"]))
    # Change ONLY Rtv around the archived #20 fit. Never change V0 or Vinit.
    with ThreadPoolExecutor(max_workers=5) as pool:
        runs = list(pool.map(run, [(r,1) for r in data]+[(anchor,k) for k in (2,4,8)]))
    save("native.csv", runs)
    selected, ranges = {}, []
    for s in groups:
        rows = [r for r in runs if r["subject"]==s and r["tv_factor"]==1]
        selected[s] = min(rows, key=lambda r:r["J_EON"])
        near = [r for r in rows if r["J_EON"]<=1.01*selected[s]["J_EON"]]
        rec = dict(subject=s, best=selected[s]["start"], J=selected[s]["J_EON"], n=len(near))
        for field in ("Rtv","TV_peak","ESV","SV","CO"):
            rec[field+"_low"] = min(r[field] for r in near)
            rec[field+"_high"] = max(r[field] for r in near)
        ranges.append(rec)
    save("ranges.csv", ranges)
    # Common RAP screen among the three archived choices, clinical signals only.
    candidates = {}
    for rap,name in [(4,"rap-4"),(6,"metrics"),(8,"rap-8")]:
        ref = read(SRC/"evidence"/(name+".csv"))
        candidates[rap] = {int(r["subject"]):r for r in ref}
    scores = {rap:sum(float(group[s]["J_EON"]) for s in fit.DATA)
              for rap,group in candidates.items()}
    winner = min(scores, key=scores.get)
    # Only AFTER ranking compare absolute RV volumes with the author simulation.
    targets = {int(r["subject"]): r for r in read(SRC/"figure6.csv")}
    comparisons = []
    for rap, group in candidates.items():
        for s, row in group.items():
            esv,sv = float(row["ESV_ml"]),float(row["SV_ml"])
            co = float(row["CO_Lmin"])
            comparisons.append(dict(RAP=rap, subject=s, J_sum=scores[rap], chosen=int(rap==winner),
                J=row["J_EON"], ESV=esv, ESV_pct=100*(esv/float(targets[s]["esv_ml"])-1),
                SV=sv, SV_pct=100*(sv/float(targets[s]["sv_ml"])-1), CO=co,
                table_CO=fit.DATA[s][1], CO_pct=100*(co/fit.DATA[s][1]-1)))
    save("common.csv", comparisons)
    print("All native runs",len(runs),"max drift",max(r["balance"] for r in runs))
    print("RAP scores",scores,"choice",winner)


if __name__=="__main__":
    main()
