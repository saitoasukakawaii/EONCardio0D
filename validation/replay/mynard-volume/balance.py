"""Mynard Fig. 4 cross-case volume checks. Run with native.csv out_directory."""
import csv
import itertools
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar

HERE = Path(__file__).resolve().parent
STEP, T, KS = .2/148, .89, 4e-9
B = 2*1.06*500**2/(100*1333.22)  # Table II, Eqs. 16-17 in cgs


def hill(t):
    return 1/(1+(.269*T/t)**1.32)/(1+(t/(.452*T))**27.4)


PEAK = -minimize_scalar(lambda t: -hill(t), bounds=(0, T),
                        method="bounded", options={"xatol": 1e-13}).fun


def elastance(x):
    return .08+2.92*hill(x*STEP)/PEAK


def ot(p):
    # Quasi-static 0D reservoir. Pressure at the LV end used throughout.
    return 6.8*((p+10)/100)**(2/B)


def drop(v):
    return v[0]-v


def rms(v):
    return np.sqrt(np.mean(v*v))


def read(path):
    a = np.genfromtxt(path, delimiter=",", names=True, dtype=None, encoding="utf8")
    for k in a.dtype.names:
        if a[k].dtype.kind == "f" and not np.all(np.isfinite(a[k])):
            raise ValueError(f"Nonfinite {k} in {path}")
    return a


def traces(path):
    lv = read(HERE/"lv.csv")
    native = read(path)
    archive = read(HERE.parent/"mynard-followup"/"profile.csv")
    for name, onset, stop in (("normal",216,148), ("mild",810,246)):
        a = lv[lv["case"]==name]
        b = native[native["case"]==name]
        coarse, fine = (b[b["n"]==n] for n in (64,128))
        if (not np.array_equal(a["pixel"], onset+np.arange(92,stop+1,2)) or
                not np.array_equal(coarse["pixel"],fine["pixel"]) or
                np.any(np.diff(fine["pixel"])!=2)):
            raise ValueError("Unexpected control grid")
        dq, dv = (max(abs(coarse[k]-fine[k])) for k in ("q_ml_s","volume_ml"))
        print(f"{name}: 64 vs 128 substeps, max dq={dq:.6g}, dV={dv:.6g}")
        if dq > .1 or dv > .005:
            raise ArithmeticError("Check substep convergence")
        f = fine[np.isin(fine["pixel"],a["pixel"])]
        if not np.array_equal(f["pixel"],a["pixel"]):
            raise ValueError("Missing native samples")
        yield name, (a["pixel"]-onset, a["p_lv_mmHg"], f["q_ml_s"], f["volume_ml"])
    for mst in (.15,.10):
        s = archive[archive["mst"]==mst]
        if not np.array_equal(s["pixel"],np.arange(1495,1650,2)):
            raise ValueError("Unexpected severe grid")
        yield f"severe_{mst:.2f}", (s["pixel"]-1404, s["lv_pressure"], s["eon_q"], s["av_drop"])


def write(path, header, rows):
    with path.open("w",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(header.split())
        for row in rows:
            w.writerow([row[0]]+[format(v,".9g") for v in row[1:]])


def stress(x,p,q):
    # Eqs. 10-11, Q_AV used only as a proxy for the tiny source correction.
    return p/(elastance(x)*(1-KS*q))


def main(path,out):
    out.mkdir(parents=True,exist_ok=True)
    raw = dict(traces(path))
    print(f"0–180 mmHg storage span: {ot(180)-ot(0):.6f} mL")
    metrics, shared = [], []
    for name, (x,p,q,v) in raw.items():
        av, lv, tract = -drop(v), drop(stress(x,p,q)), drop(ot(p))
        err = av-lv-tract
        # Common pressure subtraction from LV only, keep LVOT and gradient fixed.
        equivalent = -err[-1]/drop(stress(x,1.,q))[-1]
        ends = [0,-1]
        residuals = []
        for shift,scale,pa,pb in itertools.product((-3,0,3),(.99,1.,1.01),(-3,0,3),(-3,0,3)):
            pp = p[ends]+np.array([pa,pb])/1.94
            vol = stress((x[ends]-shift)*scale, pp, q[ends])+ot(pp)
            residuals.append(av[-1]-drop(vol)[-1])
        metrics.append([name,x[0],x[-1],av[-1],lv[-1],tract[-1],err[-1],
                        rms(err),equivalent,min(residuals),max(residuals)])

    # Section 3.1 says LV elastance is identical across conditions. Reconstruct
    # its reciprocal from mild only, anchoring its first value to Table I.
    for name, (xx,pp,qq,vv) in raw.items():
        if name=="mild":
            continue
        for end in ([148] if name=="normal" else [148,244]):
            x = np.arange(92,end+1,2)

            def align(data):
                t,p,q,v = data
                if x[0]<t[0] or x[-1]>t[-1]:
                    raise ValueError("Cannot extrapolate")
                p,q,v = (np.interp(x,t,y) for y in (p,q,v))
                return p/(1-KS*q), -drop(v), drop(ot(p))

            fm,am,tm = align(raw["mild"])
            u = (fm[0]/elastance(x[0])-am+tm)/fm
            if np.any(u<=0):
                raise ArithmeticError("Negative mild compliance")
            f,a,t = align((xx,pp,qq,vv))
            tab = drop(f/elastance(x))+t
            transfer = drop(f*u)+t
            shared.append([name,x[0],end,a[-1],tab[-1],transfer[-1],
                           (a-tab)[-1],(a-transfer)[-1],rms(a-tab),rms(a-transfer),
                           max(1/u),max(elastance(x))])

    write(out/"balance.csv", "case start_px end_px av_ml lv_ml lvot_ml residual_ml "
          "rms_ml equivalent_pext_mmHg residual_min_ml residual_max_ml", metrics)
    write(out/"transfer.csv", "case start_px end_px av_ml table_ml mild_based_ml "
          "residual_table_ml residual_mild_ml rms_table_ml rms_mild_ml "
          "peak_E_mild peak_E_table", shared)


if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))
