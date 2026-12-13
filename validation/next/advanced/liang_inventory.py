"""One-factor calibration, never edit the shipped case or change thresholds."""
import argparse
import copy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
from statistics import mean
import yaml

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
SPEC=json.loads((HERE/"inventory_protocol.json").read_text(encoding="utf-8"))
TARGETS=json.loads((HERE.parent/"liang2014_targets.json").read_text(encoding="utf-8"))
ARCHIVE=json.loads((HERE/"liang_baseline.json").read_text(encoding="utf-8"))

def read_base(case):
    path=ROOT/"examples"/(case+".yaml")
    content=path.read_bytes()
    if hashlib.sha256(content).hexdigest()!=SPEC["baseline_inputs_sha256"][case]:
        raise ValueError("Baseline input changed: "+str(path))
    return yaml.safe_load(content)

def run(exe, out, case, inventory, distribution, label):
    cfg=copy.deepcopy(read_base(case))
    modules={m["name"]:m for m in cfg["modules"]}
    before=sum(m.get("Vinit",0) for m in cfg["modules"])
    selected=[modules[k] for k in distribution]
    denom=sum(m["C"] for m in selected)
    delta=inventory-before
    for m in selected:
        m["Vinit"]+=delta*m["C"]/denom
        if m["Vinit"]<0: raise ValueError("Negative storage")
    cfg["title"]="DIAGNOSTIC Liang 2014 "+label
    # Preserve all other source inputs, including zero-pressure volumes.
    if abs(sum(m.get("Vinit",0) for m in cfg["modules"])-inventory)>1e-9:
        raise ValueError("Inventory mismatch")
    work=out/label
    work.mkdir(parents=True,exist_ok=True)
    inp=work/"case.json"
    inp.write_text(json.dumps(cfg,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    cmd=[str(exe),str(inp),"--out",str(work/"result"),"--diagnostics"]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8")
    (work/"stdout.txt").write_text(p.stdout,encoding="utf-8")
    (work/"stderr.txt").write_text(p.stderr,encoding="utf-8")
    if p.returncode not in (0,2):
        return dict(label=label,case=case,status="SOLVER_ERROR",inventory_ml=inventory,command=cmd,
                    returncode=p.returncode,stderr=p.stderr)
    m=json.loads(p.stdout)
    with (work/"result/case.csv").open(newline="",encoding="utf-8") as f: raw=list(csv.DictReader(f))
    bsa=SPEC["body_surface_area_m2"]
    def col(k): return [float(z[k]) for z in raw]
    v=dict(CI_L_min_m2=m["CO_L_min"]/bsa,SV_ml_m2=m["AV_ml_per_beat"]/bsa,
           LV_Vmax_ml_m2=max(col("V_LV"))/bsa,LV_Vmin_ml_m2=min(col("V_LV"))/bsa,
           LA_Pmean_mmHg=mean(col("P_LA")),PA_Pmean_mmHg=mean(col("P_PA")),
           LV_Pmax_mmHg=max(col("P_LV")),LA_Vmax_ml_m2=max(col("V_LA"))/bsa)
    if abs(m["volume_initial_ml"]-inventory)>1e-8 or m["volume_max_drift_ml"]>1e-7:
        raise RuntimeError("Inventory audit failed")
    return dict(label=label,case=case,status="CONVERGED" if m["converged"] else "CYCLE_LIMIT",
                inventory_ml=inventory,distribution=distribution,command=cmd,
                input_sha256=hashlib.sha256(inp.read_bytes()).hexdigest(),
                cycles=m["cycles"],periodic_error=m["beat_error"],volume_drift_ml=m["volume_max_drift_ml"],
                metrics=v,mean_SVC_mmHg=mean(col("P_SVC")),mean_IVC_mmHg=mean(col("P_IVC")),
                mean_AO_mmHg=mean(col("P_AO")),
                net_loop_mismatch_ml_s=mean(col("Q_PA"))-mean(col("Q_SVC"))-mean(col("Q_IVC")))

def compare(row):
    if row["status"]!="CONVERGED": return []
    ref=TARGETS["cases"][row["case"]]
    return [dict(metric=k,target=x,computed=row["metrics"][k],relative_error=(row["metrics"][k]-x)/x,
                 within=abs(row["metrics"][k]-x)<=SPEC["metric_tolerance_relative"]*abs(x),
                 role="CALIBRATION" if row["case"]=="liang_biv" and k==SPEC["calibration_metric"] else "NOT_USED_FOR_SELECTION")
            for k,x in ref.items()]

def main(exe,out):
    exe=exe.resolve();out=out.resolve();out.mkdir(parents=True,exist_ok=True)
    case=SPEC["calibration_case"]; key=SPEC["calibration_metric"]; target=SPEC["calibration_target"]
    lo,hi=SPEC["range_ml"]; distribution=SPEC["venous_distribution"]; runs=[]
    def evaluate(x):
        row=run(exe,out,case,x,distribution,"fit_%02d"%len(runs))
        runs.append(row)
        if row["status"]!="CONVERGED": raise ArithmeticError("Calibration trial not converged")
        return row["metrics"][key]-target,row
    report={"status":"CALIBRATED_ONLY","protocol":SPEC,"baseline_archived":ARCHIVE,"trials":runs}
    try:
        fl,rl=evaluate(lo);fh,rh=evaluate(hi)
        if fl>0 or fh<0: raise ArithmeticError("CI target not bracketed in prespecified inventory domain")
        best=min([(abs(fl),rl),(abs(fh),rh)],key=lambda x:x[0])
        for _ in range(SPEC["max_bisections"]):
            if best[0]<=SPEC["calibration_resolution"]: break
            mid=(lo+hi)/2
            f,row=evaluate(mid)
            if abs(f)<best[0]: best=(abs(f),row)
            if f<0: lo=mid
            else: hi=mid
        if best[0]>SPEC["calibration_resolution"]: raise ArithmeticError("Prespecified calibration resolution not met")
        chosen=best[1]
        report["selected"]=dict(chosen,comparison=compare(chosen))
        v=chosen["inventory_ml"]
        alternate=run(exe,out,case,v,SPEC["alternative_distribution"],"same_inventory_alt_distribution")
        transfer=run(exe,out,"liang_fontan",v,distribution,"fontan_frozen_inventory")
        report["initial_distribution_test"]=dict(alternate,comparison=compare(alternate))
        report["frozen_transfer"]=dict(transfer,comparison=compare(transfer))
    except ArithmeticError as e:
        report["status"]="DIAGNOSTIC_BLOCKED";report["reason"]=str(e)
    payload=json.dumps(report,indent=2,allow_nan=False)+"\n"
    (out/"inventory.json").write_text(payload,encoding="utf-8")
    print(payload)
    # Do not fail CI on a paper miss; keep the actual failed/blocked status.
    # Unexpected exceptions or inventory errors are not suppressed by the caller.

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--exe",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args();main(a.exe,a.out)
