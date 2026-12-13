"""Compare beat 24 on direct, equal-phase grids. No interpolation or fitting."""
import csv
import sys
from pathlib import Path

import numpy as np

N = 20000
DT = 60/70/N
KEYS = (["P_"+n for n in "LV SA SV RV PA PV".split()] +
        ["V_"+n for n in "LV SA SV RV PA PV".split()] +
        ["Q_"+n for n in "AV SYS TV PUL LUNG MV".split()])
# Engineering checks for reproduction of the fixed-rate six-compartment ODEs.
# Pressure mmHg, volume mL, flow mL/s, integrated volume mL.
LIMITS = dict(P=.005, V=.005, Q=.3, I=.01)


def load(path):
    r = np.genfromtxt(path, delimiter=",", names=True, encoding="utf-8")
    if len(r) != N or not np.allclose(r["phase_s"], DT*np.arange(1,N+1), atol=1e-12, rtol=0):
        raise ValueError(f"Bad phase grid in {path}")
    if not all(np.isfinite(r[k]).all() for k in KEYS):
        raise ValueError(f"Missing/nonfinite value in {path}")
    return r


def main(out, clock):
    e = load(out/("cvsim6_clock.csv" if clock else "cvsim6.csv"))
    prefix = "aligned-" if clock else ""
    ok = True
    with (out/(prefix+"metrics.csv")).open("w", newline="") as f, (out/(prefix+"samples.csv")).open("w", newline="") as g:
        w = csv.writer(f, lineterminator="\n")
        s = csv.writer(g, lineterminator="\n")
        w.writerow("clock signal eon_mean ref_mean rmse max_abs rmse_limit within".split())
        s.writerow(["source","phase_s"]+KEYS)
        for mode in (("native",) if clock else ("paced", "native")):
            ref = load(out/(mode+".csv"))
            for source, r in (("eon",e), (mode,ref)):
                if source=="eon" and mode=="native" and not clock:
                    continue
                drift = np.max(abs(sum(r[k] for k in KEYS if k.startswith("V_"))-5150))
                if drift > (1e-7 if source=="eon" else .005):
                    raise ValueError((source, "volume", drift))
                print(source, "max total volume error", drift, "arterial pressure",
                      min(r["P_SA"]), max(r["P_SA"]))
                for row in r[199::200]:
                    s.writerow([source]+[format(row[k],".11g") for k in ["phase_s"]+KEYS])
            for key in KEYS + ["I_"+k[2:] for k in KEYS if k.startswith("Q_")]:
                if key.startswith("I_"):
                    # Identical endpoint quadrature on the two solvers.
                    a = np.atleast_1d(e["Q_"+key[2:]].sum()*DT)
                    b = np.atleast_1d(ref["Q_"+key[2:]].sum()*DT)
                else:
                    a, b = e[key], ref[key]
                rmse = np.sqrt(np.mean((a-b)**2))
                limit = LIMITS[key[0]]
                values = [a.mean(),b.mean(),rmse,max(abs(a-b)),limit]
                w.writerow([mode,key]+[format(v,".11g") for v in values]+[int(rmse <= limit)])
                if rmse > limit:
                    print("OUTSIDE",mode,key,rmse,limit)
                    if mode=="paced" or clock:
                        ok = False
    # Native pacemaker timing is a separate sensitivity check.
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), "--clock" in sys.argv))
