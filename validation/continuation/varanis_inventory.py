"""NEXT-05: test different, explicitly defined initial-condition perturbations.

The original Varanis pressure-coordinate and native baselines are archived.
These are NEW initial-state protocols, not new paper parameters or a fit.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import numpy as np
import yaml

ROOT=Path(__file__).resolve().parents[2]
ART=ROOT/"validation/replay/arteries"
SPEC=json.loads((Path(__file__).with_name("protocol.json")).read_text(encoding="utf-8"))["varanis"]
base_ref=runpy.run_path(str(ART/"check.py"))
T=base_ref["T"]
INIT=np.array(base_ref["INIT"],float)
names=["AO","SYS","RA","RV","PA","PUL","LA","LV"]
ix=[0,2,4,5,6,8,10,11]
flow_names=["Qsa","Qsv","Qpa","Qpv"]
flow_ix=[1,3,7,9]

def storage(p):
    return -1.47*np.expm1(-.023*p)/.023
def coordinates(x):
    return np.array([storage(x[0]),1.46*x[2],20*x[4],x[5],.09*x[6],2.67*x[8],46.7*x[10],x[11]])
def inventory(x):return float(np.sum(coordinates(x)))
def mutate(label):
    x=INIT.copy()
    if label=="global_minus10":x*=.9
    elif label=="global_plus10":x*=1.1
    elif label=="mass_neutral_RA_to_LA":
        x[4]-=5./20;x[10]+=5./46.7
    else:raise ValueError(label)
    return x

def reference(x):
    # Reuse the independent pressure-coordinate equations, NOT the old output.
    f=base_ref["ref"]
    f.__globals__["INIT"]=x.tolist()
    return f("nominal",False)

def measure_native(y):
    t=y[:,0]
    if y.shape!=(30000,9) or not np.isfinite(y).all():raise ValueError("Invalid native trace")
    np.testing.assert_allclose(t,T,atol=1e-12,rtol=0)
    vals=[]
    for i in range(27,37):
        sel=(t>=.8*i)&(t<.8*(i+1))
        p=y[sel,1];v=y[sel,2]
        sv=np.ptp(v)
        vals.append([p.max(),p.min(),p.mean(),np.ptp(p),sv,sv*.075])
    return np.mean(vals,axis=0)
def main(exe,out):
    out=out.resolve();out.mkdir(parents=True,exist_ok=False)
    src=ART/"native/nominal.yaml";baseline=yaml.safe_load(src.read_text())
    with (ART/"summary.csv").open(newline="") as f:
        old={r["metric"]:float(r["EON"]) for r in csv.DictReader(f) if r["case"]=="nominal"}
    paper=np.array(base_ref["PAPER"]["nominal"]);limits=base_ref["PAPER_LIMIT"]
    initial_total=inventory(INIT);rows=[]
    for label in SPEC["cases"]:
        x=mutate(label);v=coordinates(x);cfg=yaml.safe_load(src.read_text())
        cfg["title"]="Varanis initial-state challenge "+label
        m={a["name"]:a for a in cfg["modules"]}
        for k,val in zip(names,v):m[k]["Vinit"]=float(val)
        for k,j in zip(flow_names,flow_ix):m[k]["Qinit"]=float(x[j])
        assert m["Qpa"]["R"]==.003761
        dest=out/label;dest.mkdir()
        inp=dest/"case.yaml";inp.write_text(yaml.safe_dump(cfg,sort_keys=False))
        command=[str(exe.resolve()),str(inp),str(dest/"native.csv"),"4"]
        p=subprocess.run(command,capture_output=True,text=True)
        (dest/"stdout.txt").write_text(p.stdout);(dest/"stderr.txt").write_text(p.stderr);p.check_returncode()
        native=np.loadtxt(dest/"native.csv",delimiter=",",skiprows=1)
        ref=reference(x)
        np.savetxt(dest/"independent_pressure_states.csv",np.column_stack([T,ref]),delimiter=",",
                   header="time_s,P_AO,Q_sa,P_SYS,Q_sv,P_RA,V_RV,P_PA,Q_pa,P_PUL,Q_pv,P_LA,V_LV",comments="")
        # Different coordinates, independently reconstructed aortic storage.
        ref_columns=np.column_stack([ref[:,0],ref[:,11],ref[:,5],storage(ref[:,0])])
        diff=np.max(np.abs(native[:,1:5]-ref_columns),axis=0)
        np.testing.assert_array_less(diff,[.1,.1,.1,.1])
        actual=measure_native(native);independent=base_ref["measures"](ref)
        np.testing.assert_allclose(actual,independent,atol=.04,rtol=0)
        vtot=np.array([inventory(state) for state in ref])
        ref_drift=float(np.max(np.abs(vtot-inventory(x))))
        # Adaptive pressure-coordinate integration does not conserve the
        # nonlinear transformed inventory to machine epsilon.
        if ref_drift>1e-3:raise ValueError("Independent transformed inventory drift")
        native_drift,lv_err,ao_err=map(float,p.stdout.split())
        if max(native_drift,lv_err,ao_err)>1e-7:raise ValueError("Native inventory/transport drift")
        comparison=[]
        for k,val,refval,target,lim in zip(base_ref["METRICS"],actual,independent,paper,limits):
            comparison.append(dict(metric=k,computed=float(val),independent=float(refval),
                archived_nominal=old[k],change_from_nominal=float(val-old[k]),paper=float(target),
                paper_error=float(val-target),paper_limit=float(lim),within_original_limit=bool(abs(val-target)<=lim)))
        rows.append(dict(case=label,command=command,input_sha256=hashlib.sha256(inp.read_bytes()).hexdigest(),
            initial_x=x.tolist(),inventory_ml=inventory(x),inventory_change_ml=inventory(x)-initial_total,
            native_inventory_drift_ml=native_drift,LV_balance_ml=lv_err,AO_balance_ml=ao_err,
            independent_transformed_inventory_drift_ml=ref_drift,independent_max_abs_difference=diff.tolist(),
            metrics=comparison))
    report=dict(scope=SPEC["scope"],original_R6=.003761,baseline_inventory_ml=initial_total,
                baseline_source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
                cases=rows,engineering_pass=True,
                author_protocol="Section 2.3 does not specify which perturbations preserve inventory")
    data=json.dumps(report,indent=2,allow_nan=False)+"\n";(out/"comparison.json").write_text(data);print(data)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--exe",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args();main(a.exe,a.out)
