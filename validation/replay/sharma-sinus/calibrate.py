"""Adjust two scalars on LV peak and signed AV minimum. Never fit AO pressure."""
import csv
from pathlib import Path
import subprocess
import json
import numpy as np
import yaml
from diagnose import ROOT, OUT, features, rmse, score, time, pressure
from independent import propagate
from curves import compare, calibrate

obs = yaml.safe_load((ROOT/"validation/val/readings.yaml").read_text())["sharma"]
goal = np.array([max(calibrate(obs["P_LV"])[1]),min(calibrate(obs["Q_AV"])[1])])
baseline = ROOT/"examples/sharma.yaml"
sig = "phase_s P_AO P_SA P_LV V_LV Q_AV Q_AO Mean_Q_AV Mean_Q_AO Theta_rad_AV".split()


def native(label,param,z,n):
    cfg = yaml.safe_load(baseline.read_text())
    cfg["title"] = "Sharma 2026 / "+label+" / exploratory fit" if param else "Sharma baseline"
    cfg["steps_per_cycle"]=n
    m={x["name"]:x for x in cfg["modules"]}
    if param:
        m["AV"]["Kv"]=float(z[1])
        if param=="resistance":
            m["SA"]["R"]=float(z[0])
        elif param=="volume":
            m["SV"]["Vinit"]=float(z[0])
        else:
            raise ValueError(param)
    path=OUT/(label+".yaml")
    path.write_text(yaml.safe_dump(cfg,sort_keys=False))
    r=subprocess.run(["build/eon-cardio0d",path,"--out",OUT],capture_output=True,text=True)
    if r.returncode not in (0,2):
        raise RuntimeError(r.stderr)
    meta=json.loads(r.stdout)
    if meta["cycles"]!=30 or meta["volume_max_drift_ml"]>1.e-7:
        raise ValueError(meta)
    wave=path.with_suffix(".csv")
    y=np.genfromtxt(wave,delimiter=",",names=True,usecols=sig)
    if len(y)!=n or not all(np.isfinite(y[k]).all() for k in sig):
        raise ValueError(label)
    balance = .08*np.diff(y["P_AO"])-(y["Mean_Q_AV"]-y["Mean_Q_AO"])[1:]/n
    if max(abs(balance))>1e-9:
        raise ValueError(label)
    return y,wave


def fit(param):
    # Alternative assumptions: either peripheral load or initial stressed storage.
    # Leave sinus R, L, C, all chamber laws, period and output clock untouched.
    first = 1.07 if param=="resistance" else 205.
    scale = np.array([.04 if param=="resistance" else 15.,1.])
    z=np.array([first,7.])
    lo,hi=np.array([first*.85,3.5]),np.array([first*1.15,7.])
    def loss(x):
        y,_=native("trial_"+param,param,x,10000)
        value=np.array([y["P_LV"].max(),y["Q_AV"].min()])
        print("TRIAL",param,*x,*value)
        return value-goal
    # Finite-difference Jacobian followed by rank-one secant updates.
    e=loss(z)
    delta=np.diag([scale[0],-scale[1]])
    J=np.column_stack([(loss(z+d)-e)/d[i] for i,d in enumerate(delta)])
    for _ in range(6):
        updated=np.clip(z-np.linalg.solve(J,e),lo,hi)
        s=(updated-z)/scale
        if s@s<1.e-10:
            break
        new=loss(updated)
        J+=np.outer(new-e-J@(updated-z),s/scale)/(s@s)
        z,e=updated,new
        if max(abs(e)/[.1,.5])<=1:
            break
    return z


def report(label,param,z,n,points,matrices):
    y,wave=native(label,param,z,n)
    exact=propagate(wave,(.08,1.6,20.5,.003,.000062,
                          z[0] if param=="resistance" else 1.07,.0017,.075))
    matrices.writerow(exact)
    row=features(label,y,points)
    curves=[]
    compare(label,obs,wave,curves,[])
    checks={r["channel"]:r["nrmse_pct"] for r in curves}
    net=float(y["Mean_Q_AV"].mean())
    union=[label,n,z[0],z[1],y["P_LV"].max(),y["Q_AV"].min(),net,np.ptp(y["P_AO"]),
           *[checks[k] for k in ("P_LV","V_LV","Q_AV","PV_phase")],*row[1:3],*row[5:]]
    print("FITTED",",".join(map(str,union)))
    if n==20000:
        i=np.arange(1,n+1)
        t=y["phase_s"]
        keep=(i%40==0)|((t>=.30)&(t<.455)&(i%5==0))
        for vals in zip(*(y[k][keep] for k in sig[:7])):
            print("SAMPLE",label+","+",".join("%.9g"%x for x in vals))
    return union


def main():
    OUT.mkdir(exist_ok=True,parents=True)
    print("TARGET",*goal)
    with (OUT/"cross.csv").open("w") as s,(OUT/"observed.csv").open("w") as p,(OUT/"matrix.csv").open("w") as m:
        w,points,matrices=csv.writer(s),csv.writer(p),csv.writer(m)
        w.writerow("case steps load Kv LV_peak Qmin net PP P_nrmse V_nrmse Q_nrmse PV_nrmse min max closed_ms rmse bias oscillation_rmse tail_rmse period_ms lag_ms max_timing_ms a1 a5 max_swing_error match".split())
        points.writerow("case region phase_s paper_mmHg eon_mmHg difference_mmHg".split())
        matrices.writerow("case closed_ms samples T_ms decay_ms ratio Psas Qsas Psat Qsat Psvn display_max_mmHg".split())
        w.writerow(report("original",None,[1.07,7.],20000,points,matrices))
        for param in ["resistance","volume"]:
            z=fit(param)
            for n in [20000,40000]:
                w.writerow(report(param+("_fine" if n==40000 else ""),param,z,n,points,matrices))


if __name__=="__main__":
    main()
