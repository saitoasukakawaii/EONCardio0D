"""New time integrator: run only new numerical paths, retain original paper targets."""
import argparse,csv,hashlib,json,subprocess
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
OLD=json.loads((ROOT/"experimental/hybrid/liang_receipt.json").read_text())["report"]["cases"]
SPEC=json.loads((ROOT/"validation/next/liang2014_targets.json").read_text())
def run(exe,out,case,beats,steps,mode,tol):
    src=ROOT/"examples"/(case+".yaml")
    cmd=[str(exe.resolve()),str(src),str(out),mode,str(steps),str(beats),str(tol)]
    proc=subprocess.run(cmd,capture_output=True,text=True)
    out.mkdir(parents=True,exist_ok=True);(out/"stdout.txt").write_text(proc.stdout);(out/"stderr.txt").write_text(proc.stderr)
    if proc.returncode:raise RuntimeError(case+" "+proc.stderr)
    s=json.loads((out/"summary.json").read_text());y=np.genfromtxt(out/"waveform.csv",delimiter=",",names=True)
    q={a["branch"]:float(a["net_ml"]) for a in csv.DictReader((out/"transport.csv").open())}
    assert len(y)==steps and all(np.isfinite(y[k]).all() for k in y.dtype.names)
    assert s["volume_drift_ml"]<=1e-7 and s["local_balance_ml"]<=1e-7 and s["bdf2"]>0
    if mode=="adaptive":assert s["max_accepted_estimate"]<=1
    if case.startswith("liang"):
        b=SPEC["body_surface_area_m2"];sv=q["AV"]
        vals=dict(CI_L_min_m2=sv*SPEC["heart_rate_bpm"]/1000/b,SV_ml_m2=sv/b,
          LV_Vmax_ml_m2=float(y["V_LV"].max())/b,LV_Vmin_ml_m2=float(y["V_LV"].min())/b,
          LA_Pmean_mmHg=float(y["P_LA"].mean()),PA_Pmean_mmHg=float(y["P_PA"].mean()),
          LV_Pmax_mmHg=float(y["P_LV"].max()),LA_Vmax_ml_m2=float(y["V_LA"].max())/b)
        paper=[dict(metric=k,computed=vals[k],published=v,relative_error=vals[k]/v-1,
           within_screen=bool(s["periodic"] and abs(vals[k]/v-1)<=SPEC["screen_relative_tolerance"]))
           for k,v in SPEC["cases"][case].items()]
    else:vals={k+"_max":float(y[k].max()) for k in ("P_LV","Q_AV","Q_MV","Q_PValve","Q_TV")};vals["KG_left_min_mm"]=1000*float(y["KG_m_Left"].min());paper=[]
    return dict(command=cmd,input_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),summary=s,metrics=vals,paper=paper)
def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",required=True,type=Path);p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);results={}
    for case in ("liang_biv","liang_fontan"):
        beats=OLD[case]["summary"]["cycles"]
        runs=[run(a.exe,a.out/(case+"_"+str(n)),case,beats,n,"fixed",1e-4) for n in (800,1600)]
        results[case]={"runs":runs,"step_change":{k:abs(runs[0]["metrics"][k]-v) for k,v in runs[1]["metrics"].items()},
          "archived_BE_metrics":{v["metric"]:v["computed"] for v in OLD[case]["metrics"]}}
        print(json.dumps({case:results[case]},allow_nan=False),flush=True)
    # Fixed physical 11-beat KS input; compare different scheme only.
    results["ks_full"]={"runs":[run(a.exe,a.out/"ks_full", "ks_full",11,10000,"fixed",1e-4)]}
    print(json.dumps({"ks_full":results["ks_full"]},allow_nan=False),flush=True)
    (a.out/"report.json").write_text(json.dumps({"scope":"New BDF2 guarded path, original paper inputs; no physical promotion","cases":results},indent=2,allow_nan=False)+"\n")
if __name__=="__main__":main()
