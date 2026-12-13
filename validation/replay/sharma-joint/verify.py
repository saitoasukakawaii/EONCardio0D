"""Resolve valve events by independent Radau integration over the final saved beat."""
import json
import subprocess
import csv

import numpy as np
import yaml
from joint import ROOT, OUT, HERE, assess, writer
from timing import HEADER, Ignore
from diagnose import stiff, rmse
from independent import propagate


def run(n):
    cfg = yaml.safe_load((HERE/"joint_fit.yaml").read_text())
    if cfg["steps_per_cycle"]!=40000:
        raise ValueError("Unexpected published grid")
    m={v["name"]:v for v in cfg["modules"]}
    src=HERE/"joint_fit.yaml"
    if n!=40000:
        cfg["steps_per_cycle"]=n
        src=OUT/f"joint_{n}.yaml"
        src.write_text(yaml.safe_dump(cfg,sort_keys=False))
    proc=subprocess.run([ROOT/"build/eon-cardio0d",src,"--out",OUT],capture_output=True,text=True)
    if proc.returncode not in (0,2):
        raise ValueError(proc.stderr)
    f=OUT/(src.stem+".csv")
    with f.open() as stream:
        names=stream.readline().strip().split(",")
        data=np.loadtxt(stream,delimiter=",")
    info=json.loads(proc.stdout)
    if (info["cycles"]!=30 or info["volume_max_drift_ml"]>1e-7
        or data.shape!=(n,len(names)) or not np.isfinite(data).all()):
        raise ValueError(info)
    y=dict(zip(names,data.T))
    np.testing.assert_allclose(y["phase_s"],np.arange(1,n+1)/n,atol=1e-12,rtol=0)
    for node, inlet, outlet in [("LV","MV","AV"),("AO","AV","AO")]:
        lhs=np.diff(y["V_"+node])
        rhs=(y["Mean_Q_"+inlet]-y["Mean_Q_"+outlet])[1:]/n
        np.testing.assert_allclose(lhs,rhs,rtol=0,atol=1e-10)
    mitral=[]
    values=assess(src.stem,y,f,info["volume_max_drift_ml"],Ignore(),mitral)
    ref,stats=stiff.integrate(y,True,"Radau",av_vortex=m["AV"]["Kv"],
                              atrial_start=m["LA"]["start"],lv_zero=m["LV"]["V0"])
    err=stiff.errors(y,ref,y["phase_s"])
    if stats["volume_drift_mL"]>1e-7 or len(err)<30:
        raise ValueError(stats)
    closed=next(t for v,e,t in stats["events"] if v=="AV" and e=="closed")
    native=y["phase_s"][np.flatnonzero(y["Theta_rad_AV"]>0)[-1]+1]
    mat=propagate(f)[6]
    ok=(err["P_AO"]["max_abs"]<=.05 and abs(closed-native)<=1.e-4 and mat<1.e-6
        and all(err[k]["rmse"]<lim for k,lim in
                [("P_LV",.05),("V_LV",.05),("Q_AV",1.),("Q_MV",1.)]))
    if n==40000:
        writer(OUT/"mitral_new.csv","case t_s reference native delta",mitral)
        writer(OUT/"radau.csv","channel max_abs t_max_s rmse",
               ([k,d["max_abs"],d["t_max_s"],d["rmse"]] for k,d in err.items()))
    return values+[1000*closed,1000*native,err["P_AO"]["max_abs"],mat,int(ok)]


if __name__=="__main__":
    OUT.mkdir(exist_ok=True,parents=True)
    rows=[run(n) for n in (40000,80000)]
    writer(OUT/"verified.csv",HEADER+" radau_ms native_ms max_pressure expm_max numerical",rows)
    for r in rows:
        print("JOINT",*r)
    if any(r[15:18]!=[7,1,1] or not r[-1] for r in rows):
        raise ValueError("Joint calibration did not meet figure or numerical checks")
