"""NEXT-06/11: frozen healthy calibration, transfer pre-existing pathology hypotheses.

No re-fit, no source parameter correction, and no re-run of the already
archived healthy or original-pathology calculations.
"""
import argparse
import copy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import numpy as np
import yaml

ROOT=Path(__file__).resolve().parents[2]
SPEC=json.loads(Path(__file__).with_name("protocol.json").read_text(encoding="utf-8"))["sharma"]
OLD=ROOT/"validation/val/evidence/literature/metrics.csv"
BASE=ROOT/"examples/joint_sharma.yaml"
def scenario(index,steps):
    cfg=yaml.safe_load(BASE.read_bytes())
    p={x["name"]:x for x in cfg["modules"]}
    assert cfg["steps_per_cycle"]==40000 and cfg["max_cycles"]==30
    assert p["AV"]["max_deg"]==75 and p["AV"]["ref_deg"]==75
    before=sum(x.get("Vinit",0) for x in cfg["modules"])
    cfg["title"]="Frozen joint-calibrated Sharma S%d at %d steps"%(index,steps)
    cfg["steps_per_cycle"]=steps
    p["AV"]["max_deg"]=49
    if index>=2:
        emax=p["LV"]["Ep"]+p["LV"]["Ea"];p["LV"]["Ep"]=.12;p["LV"]["Ea"]=emax-.12
    if index==3:p["SA"]["C"]=1.2
    assert sum(x.get("Vinit",0) for x in cfg["modules"])==before
    return cfg

def run(exe,dest,index,steps):
    cfg=scenario(index,steps);dest.mkdir()
    inp=dest/"case.json";inp.write_text(json.dumps(cfg,indent=2,allow_nan=False)+"\n")
    wave=dest/"native";wave.mkdir()
    cmd=[str(exe.resolve()),str(inp),"--out",str(wave),"--diagnostics"]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8")
    (dest/"stdout.txt").write_text(p.stdout);(dest/"stderr.txt").write_text(p.stderr)
    if p.returncode not in (0,2):raise RuntimeError(p.stderr)
    info=json.loads(p.stdout)
    y=np.genfromtxt(wave/"case.csv",delimiter=",",names=True)
    if y.shape!=(steps,) or info["cycles"]!=30 or info["volume_max_drift_ml"]>1e-7:
        raise ValueError("Unexpected computation")
    if any(not np.isfinite(y[k]).all() for k in y.dtype.names):raise ValueError("Nonfinite wave")
    dt=info["dt_s"]
    np.testing.assert_allclose(y["phase_s"],np.arange(1,steps+1)*dt,atol=1e-12,rtol=0)
    residuals={}
    for node,up,dn in [("LV","MV","AV"),("AO","AV","AO")]:
        lhs=np.diff(y["V_"+node])
        rhs=dt*(y["Mean_Q_"+up][1:]-y["Mean_Q_"+dn][1:])
        residuals[node]=float(np.max(np.abs(lhs-rhs)))
        if residuals[node]>1e-8:raise ValueError("Transport mismatch")
    q=y["Q_AV"];opened=q>0
    if not np.any(opened):raise ValueError("No forward ejection")
    z=dict(AV_net_mL=float(info["AV_ml_per_beat"]),
           LV_stroke_volume_mL=float(np.ptp(y["V_LV"])),
           PP_AO=float(np.ptp(y["P_AO"])),
           dP_peak=float(np.max((y["P_LV"]-y["P_AO"])[opened])),
           P_LV_max=float(np.max(y["P_LV"])),
           Q_AV_peak=float(np.max(q)),
           Q_AV_reverse_endpoint_ml=float(dt*np.maximum(-q,0).sum()))
    return dict(steps=steps,input_sha256=hashlib.sha256(inp.read_bytes()).hexdigest(),command=cmd,
        convergence=info["converged"],periodic_error=info["beat_error"],
        volume_drift_ml=info["volume_max_drift_ml"],local_balance_ml=residuals,metrics=z)

def main(exe,out):
    out=out.resolve();out.mkdir(parents=True,exist_ok=False)
    with OLD.open(newline="") as f:old={r["case"]:r for r in csv.DictReader(f)}
    cases={}
    for i in range(1,4):
        case="sharma_s"+str(i)
        coarse=run(exe,out/(case+"_40000"),i,40000)
        fine=run(exe,out/(case+"_80000"),i,80000)
        target=SPEC["cases"][case]
        comparisons=[]
        for k,goal in target.items():
            f=fine["metrics"][k];c=coarse["metrics"][k]
            if abs(f-c)>SPEC["numerical_limit"][k]:
                raise ValueError("Step refinement beyond fixed limit: "+case+"/"+k)
            comparisons.append(dict(metric=k,target=goal,archived_original_hypothesis=float(old[case][k]),
                computed=f,relative_error=f/goal-1,within_original_screen=abs(f/goal-1)<=.05,
                coarse_fine_abs_difference=abs(f-c),role="PREVIOUSLY_USED_FOR_PATHOLOGY_SELECTION" if
                    (i,k) in [(1,"dP_peak"),(2,"AV_net_mL"),(3,"PP_AO")] else "NOT_USED_FOR_PRIOR_PATHOLOGY_SELECTION"))
        cases[case]=dict(coarse=coarse,fine=fine,comparisons=comparisons)
    report=dict(scope=SPEC["scope"],healthy_source_sha256=hashlib.sha256(BASE.read_bytes()).hexdigest(),
        archived_healthy_metrics="validation/replay/sharma-joint/verified.csv",cases=cases,
        status="CALIBRATED_TRANSFER_ONLY",engineering_pass=True)
    data=json.dumps(report,indent=2,allow_nan=False)+"\n";(out/"comparison.json").write_text(data);print(data)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--exe",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args();main(a.exe,a.out)
