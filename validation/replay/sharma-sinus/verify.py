"""Verify the two shipped YAMLs on the native grid and independently resolve all valve contacts."""
import csv
import json
from pathlib import Path
import subprocess
import numpy as np
import yaml
from diagnose import ROOT, HERE, OUT, features, rmse, stiff, samples
from independent import propagate

def check(stem, label, points, output):
    source = ROOT/"examples"/(stem+".yaml")
    cfg = yaml.safe_load(source.read_text())
    m = {u["name"]:u for u in cfg["modules"]}
    if label=="volume":
        original=yaml.safe_load((ROOT/"examples/sharma.yaml").read_text())
        restored=yaml.safe_load(source.read_text())
        restored["title"]=original["title"]
        ports={u["name"]:u for u in restored["modules"]}
        ports["SV"]["Vinit"]=205.
        ports["AV"]["Kv"]=7.
        if original!=restored:
            raise ValueError("The fit may only alter two numbers")
    with (HERE/"cross.csv").open() as f:
        frozen=next(r for r in csv.DictReader(f) if r["case"]==label)
    proc=subprocess.run(["build/eon-cardio0d",source,"--out",OUT],capture_output=True,text=True)
    if proc.returncode not in (0,2):
        raise ValueError(proc.stderr)
    info=json.loads(proc.stdout)
    wave=OUT/(stem+".csv")
    with wave.open() as f:
        keys=f.readline().strip().split(",")
        data=np.loadtxt(f,delimiter=",")
    y=dict(zip(keys,data.T))
    if info["cycles"]!=30 or info["volume_max_drift_ml"]>=1e-7 or not np.isfinite(data).all():
        raise ValueError(info)
    t=y["phase_s"]
    np.testing.assert_allclose(t,np.arange(1,20001)/20000,atol=1e-12,rtol=0)
    balance=.08*np.diff(y["P_AO"])-(y["Mean_Q_AV"]-y["Mean_Q_AO"])[1:]/20000
    if np.max(abs(balance))>1e-9:
        raise ValueError("AO balance")
    expected=(label=="volume")
    row=features(label,y,points)
    if row[-1]!=int(expected) or len(samples)!=58:
        raise ValueError("Unexpected figure assessment")
    names="min max closed_ms rmse bias oscillation_rmse tail_rmse period_ms lag_ms max_timing_ms a1 a5 max_swing_error".split()
    np.testing.assert_allclose([*row[1:3],*row[5:-1],y["Mean_Q_AV"].mean()],
                               [float(frozen[k]) for k in names+["net"]],atol=.001,rtol=0)
    stored=np.genfromtxt(HERE/"waves.csv",delimiter=",",names=True,dtype=None,encoding="utf8")
    group=stored[stored["case"]==label]
    if len(group)!=1042:
        raise ValueError("Missing archived sample")
    index=np.rint(group["phase_s"]*20000).astype(int)-1
    for k in group.dtype.names[1:]:
        np.testing.assert_allclose(y[k][index],group[k],atol=.001,rtol=0)
    propagate(wave)
    ref,stats=stiff.integrate(y,True,"Radau",av_vortex=m["AV"]["Kv"])
    closure=[x[2] for x in stats["events"] if x[:2]==["AV","closed"]][-1]
    e=y["P_AO"]-ref["P_AO"]
    region=(t>=.31)&(t<=.44)
    values=[label,rmse(e),max(abs(e)),rmse(e[region]),1000*closure,row[5],
            np.max(abs(balance)),info["volume_max_drift_ml"]]
    output.writerow(values)
    print("NATIVE",",".join(map(str,values)))
    if max(abs(e))>.05 or abs(1000*closure-row[5])>.1:
        raise ValueError("Independent valve integration mismatch")

if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/"measured.csv").open("w") as p,(OUT/"verified.csv").open("w") as f:
        points,summary=csv.writer(p),csv.writer(f)
        points.writerow("case region phase_s paper_mmHg eon_mmHg difference_mmHg".split())
        summary.writerow("case rmse_mmHg max_mmHg local_rmse_mmHg Radau_closed_ms EON_closed_ms balance_ml drift_ml".split())
        check("sharma","original",points,summary)
        check("sharma_sinus_fit","volume",points,summary)
