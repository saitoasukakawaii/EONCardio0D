"""Test the LV reference volume hypothesis, with Qmi excluded from model selection."""
import csv
import json
from pathlib import Path
import sys
import subprocess

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
S = HERE.parent / "sharma-sinus"
sys.path.insert(0, str(S))
from diagnose import features, rmse
from curves import calibrate, compare

OUT = ROOT / "results/sharma-joint"
OBS = yaml.safe_load((ROOT/"validation/val/readings.yaml").read_text())["sharma"]
BASE = ROOT/"examples/sharma.yaml"
SOURCES = {"original": BASE, "central": ROOT/"examples/sharma_sinus_fit.yaml",
           "selected": S/"pressure_fit.yaml"}


def writer(path, fields, rows):
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(fields.split())
        w.writerows(rows)


def constraints():
    # Use only the clearly visible near-isovolumic and slow ejection portions.
    # Direct conversion of the measured P(t) to V(t), no solution-derived signal.
    x, p = calibrate(OBS["P_LV"])
    t, v = calibrate(OBS["V_LV"])
    mask = ((t >= .20-1e-8) & (t <= .40+1e-8))
    z = t[mask]
    e = .07+2.43*np.where(z<=.30, .5-.5*np.cos(np.pi*z/.30),
                          .5+.5*np.cos(np.pi*(z-.30)/.15))
    p_sample = np.interp(z,x,p)
    v0 = v[mask]-(p_sample-1)/e
    writer(OUT/"law.csv", "phase_s P_interp V E implied_V0 P_err_table P_err_zero",
           zip(z,p_sample,v[mask],e,v0,(5-v0)*e,-v0*e))


def run(label, src, change):
    c = yaml.safe_load(src.read_text())
    lv = next(m for m in c["modules"] if m["name"]=="LV")
    assert lv["V0"]==5 and lv["Vinit"]==130
    if change:
        c["title"] = "Sharma 2026 / "+label+" / LV zero-volume hypothesis, exploratory"
        lv["V0"] = 0
        if change=="paired":
            lv["Vinit"] -= 5
    path = OUT/(label+".yaml")
    path.write_text(yaml.safe_dump(c, sort_keys=False))
    proc = subprocess.run([ROOT/"build/eon-cardio0d",path,"--out",OUT],
                          capture_output=True,text=True)
    if proc.returncode not in (0,2):
        raise ValueError(proc.stderr)
    info = json.loads(proc.stdout)
    f = path.with_suffix(".csv")
    with f.open() as stream:
        names=stream.readline().strip().split(",")
        data=np.loadtxt(stream,delimiter=",")
    n = c["steps_per_cycle"]
    if info["cycles"]!=30 or data.shape!=(n,len(names)) or not np.isfinite(data).all():
        raise ValueError(info)
    y = dict(zip(names,data.T))
    residual = np.diff(y["V_LV"])-(y["Mean_Q_MV"]-y["Mean_Q_AV"])[1:]/n
    if info["volume_max_drift_ml"]>1.e-7 or max(abs(residual))>1.e-10:
        raise ValueError("mass balance")
    return y, f, info["volume_max_drift_ml"]


def assess(label, y, f, drift, points, mitral):
    r = features(label,y,points)
    t = y["phase_s"]
    qc = np.loadtxt(HERE/"qmi.csv",delimiter=",",skiprows=1)
    tq, qref = calibrate(dict(axis=OBS["Q_AV"]["axis"],xy=qc))
    qhat = np.interp(tq,t,y["Q_MV"])
    mitral.extend(zip([label]*len(tq),tq,qref,qhat,qhat-qref))
    a = []
    compare(label,OBS,f,a,[])
    d = {v["channel"]:v["nrmse_pct"] for v in a}
    net = y["Mean_Q_AV"].mean()
    peak = y["P_LV"].max()
    pp = np.ptp(y["P_AO"])
    tests = [115<=peak<=120,51.7<=net<=85.7,33.2<=pp<=52.4,
             *[d[k]<=10 for k in ("P_LV","V_LV","Q_AV","PV_phase")]]
    qmi = 100*rmse(qhat-qref)/np.ptp(qref)
    return [label,len(t),peak,net,pp,d["P_LV"],d["V_LV"],d["Q_AV"],d["PV_phase"],
            r[6],r[8],r[12],qmi, y["Q_MV"][(t>.4)&(t<.8)].max(),
            y["Q_MV"][t>.8].max(),int(sum(tests)),r[-1],int(qmi<=10),drift]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    constraints()
    rows,mitral,invariance=[],[],[]
    with (OUT/"pressure.csv").open("w",newline="") as output:
        points = csv.writer(output,lineterminator="\n")
        points.writerow("case region t_s reference native delta".split())
        for name,path in SOURCES.items():
            for mode in (["","paired","fixed"] if name=="original" else ["","paired"]):
                label = name+("_"+mode if mode else "")
                y,f,drift = run(label,path,mode)
                rows.append(assess(label,y,f,drift,points,mitral))
                if not mode:
                    earlier = y
                elif mode=="paired":
                    for key in y:
                        delta = -5 if key=="V_LV" else 0
                        err = np.abs((y[key]-earlier[key])-delta)
                        invariance.append([name,key,delta,max(err),rmse(err)])
    writer(OUT/"scores.csv","case n LV_peak net PP P_pct V_pct Q_pct PV_pct AO_rmse AO10_rmse maxlag_ms MV_pct E_peak A_peak old7 sinus_ok mitral_ok drift",rows)
    writer(OUT/"mitral.csv","case t_s reference native delta",mitral)
    writer(OUT/"invariance.csv","case channel expected max_error rmse",invariance)
    if max(row[3] for row in invariance if row[1] in ("P_AO","P_LV","V_LV")) > 1e-4:
        raise ValueError("Reference-volume translation changed the dynamics")


if __name__=="__main__":
    main()
