"""Independent SciPy reference on the identical physical time grid.

Synthetic closed-loop chamber + R/L/K vessel and static valves. Targets and
tolerances are fixed before seeing the native output. No production residual,
activation or Jacobian is imported. Full CSVs and reports remain in CI.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.integrate import solve_ivp

HERE=Path(__file__).resolve().parent
DURATION=2.
STEPS=4000
LIMITS={"pressure":0.10,"volume":0.10,"flow":2.0,"inventory":1e-7}
SOURCE=HERE/"synthetic_loop.json"

def run(exe,output):
    output.mkdir(parents=True,exist_ok=False)
    cmd=[str(exe.resolve()),str(SOURCE),"--duration",str(DURATION),
         "--steps",str(STEPS),"--method","bdf2","--out",str(output/"native")]
    proc=subprocess.run(cmd,text=True,capture_output=True,encoding="utf-8")
    (output/"stdout.txt").write_text(proc.stdout,encoding="utf-8")
    (output/"stderr.txt").write_text(proc.stderr,encoding="utf-8")
    proc.check_returncode()
    a=np.genfromtxt(output/"native/waveform.csv",delimiter=",",names=True)
    meta=json.loads((output/"native/summary.json").read_text())
    def activation(t):
        phase=t-np.floor(t)
        if phase<.3:return .5*(1-np.cos(np.pi*phase/.3))
        if phase<.5:return .5*(1+np.cos(np.pi*(phase-.3)/.2))
        return 0.
    def quantities(t,x):
        lv,art,ven,q=x
        pl=(.1+1.5*activation(t))*(lv-10)
        pa=art/2
        pv=(ven-100)/20
        av=max(pl-pa,0)/.05
        mv=max(pv-pl,0)/.08
        return pl,pa,pv,av,q,mv
    def rhs(t,x):
        pl,pa,pv,av,q,mv=quantities(t,x)
        return [mv-av,av-q,q-mv,(pa-pv-1.2*q-.001*q*abs(q))/.03]
    t=np.linspace(0,DURATION,STEPS+1)
    if a.shape!=t.shape or not np.allclose(a["time_s"],t,rtol=0,atol=5e-15):
        raise AssertionError("Unexpected native sample grid")
    sol=solve_ivp(rhs,(0,DURATION),[100,100,300,30],t_eval=t,method="Radau",
                  rtol=2e-10,atol=2e-11,max_step=.002)
    if not sol.success or sol.y.shape!=(4,len(t)):raise RuntimeError(sol.message)
    derived=np.array([quantities(s,x) for s,x in zip(t,sol.y.T)]).T
    refs=dict(zip(("V_LV","V_A","V_V"),sol.y[:3]))
    refs.update(dict(zip(("P_LV","P_A","P_V","Q_AV","Q_bed","Q_MV"),derived)))
    with (output/"independent.csv").open("w",newline="") as stream:
        writer=csv.writer(stream);writer.writerow(["time_s",*refs])
        writer.writerows(zip(t,*refs.values()))
    errors={}
    for k,v in refs.items():
        error=a[k]-v
        if not np.isfinite(error).all():raise ArithmeticError("Nonfinite "+k)
        limit=LIMITS[{"P":"pressure","V":"volume","Q":"flow"}[k[0]]]
        errors[k]=dict(max_abs=float(np.max(np.abs(error))),rmse=float(np.sqrt(np.mean(error**2))),limit=limit)
        errors[k]["passed"]=errors[k]["max_abs"]<=limit
    inventory=a["V_LV"]+a["V_A"]+a["V_V"]-500-a["external_net_ml"]
    drift=float(np.max(np.abs(inventory)))
    report=dict(scope="Synthetic native BDF2 vs independent Radau; no physical publication acceptance",
                command=cmd,input_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                samples=len(t),criteria=LIMITS,channels=errors,max_volume_residual_ml=drift,
                native_summary=meta,reference_evaluations=sol.nfev,
                passed=all(x["passed"] for x in errors.values()) and drift<=LIMITS["inventory"]
                        and meta["max_volume_residual_ml"]<=LIMITS["inventory"] and not meta["periodic_claim"])
    result=json.dumps(report,indent=2,allow_nan=False)+"\n"
    (output/"comparison.json").write_text(result,encoding="utf-8")
    print(result)
    if not report["passed"]:raise SystemExit("Independent comparison failed")
    # No overwriting prior evidence; unsupported case must fail without a summary.
    bad=subprocess.run([str(exe.resolve()),str(HERE.parents[1]/"examples/ks_full.yaml"),
                        "--duration","1","--steps","100","--out",str(output/"unsupported")],
                        text=True,capture_output=True,encoding="utf-8")
    (output/"unsupported.stderr.txt").write_text(bad.stderr,encoding="utf-8")
    if bad.returncode==0 or (output/"unsupported/summary.json").exists() or "Unsupported" not in bad.stderr and "does not support" not in bad.stderr:
        raise AssertionError("Unsupported model did not fail closed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();run(a.exe,a.out)
