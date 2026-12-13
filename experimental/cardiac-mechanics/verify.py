"""New implicit path: no rerun of archived legacy kernels. Same time grid,
published criteria and physical parameters; report failure rather than fit."""
import argparse,csv,json,hashlib,subprocess
from pathlib import Path
import numpy as np
import yaml
ROOT=Path(__file__).resolve().parents[2]
CASES={"ks_full":("examples/ks_full.yaml",11,[10000,20000]),
       "mynard":("examples/mynard.yaml",14,[10000,20000])}
def run(exe,out,source,beats,steps):
    cmd=[str(exe.resolve()),str(ROOT/source),str(out),str(steps),str(beats)]
    p=subprocess.run(cmd,capture_output=True,text=True)
    out.mkdir(parents=True,exist_ok=True)
    (out/"stdout.txt").write_text(p.stdout);(out/"stderr.txt").write_text(p.stderr)
    if p.returncode:
        return dict(status="SOLVER_ERROR",command=cmd,stderr=p.stderr,returncode=p.returncode)
    meta=json.loads((out/"summary.json").read_text())
    y=np.genfromtxt(out/"waveform.csv",delimiter=",",names=True)
    if y.shape!=(steps,) or not all(np.isfinite(y[k]).all() for k in y.dtype.names):
        raise ValueError("Invalid waveform")
    assert meta["volume_drift_ml"]<=1e-7 and meta["max_local_balance_ml"]<=1e-8
    assert meta["KG_single_substep_force_residual_N"]<=1e-6
    assert meta["beats"]==beats and meta["steps_per_beat"]==steps
    np.testing.assert_allclose(y["phase_s"],np.arange(1,steps+1)*meta["dt_s"],rtol=0,atol=1e-12)
    f={r["branch"]:float(r["net_ml"]) for r in csv.DictReader((out/"transport.csv").open())}
    if source.endswith("ks_full.yaml"):
        vals={k+"_max":float(max(y[k])) for k in ("P_LV","Q_AV","Q_MV","Q_PValve","Q_TV")}
        vals["KG_left_min_mm"]=1000*float(min(y["KG_m_Left"]))
    else:
        vals={"CO_L_min":f["AV"]*75/1000,
              "mean_SA":float(y["P_SA"].mean()),"mean_PA":float(y["P_PA"].mean()),
              "mean_LA":float(y["P_LA"].mean()),"mean_RA":float(y["P_RA"].mean())}
        for c in ("LV","RV","LA","RA"):vals["max_"+c]=float(y["V_"+c].max())
        for c in ("LV","RV"):vals["EF_"+c]=float(np.ptp(y["V_"+c])/y["V_"+c].max())
        # Independent pericardial + paired pressure elimination with actual
        # instantaneous flows; not a source-level circulation validation.
        cfg=yaml.safe_load((ROOT/source).read_text());nodes={m["name"]:m for m in cfg["modules"] if m["type"]=="Chamber"}
        h=next(m for m in cfg["modules"] if m["type"]=="MynardHeart")
        names=[h[k] for k in ("la","ra","lv","rv")]
        t=y["phase_s"];T=60/cfg["hr"];E={}
        for n in names:
            v=nodes[n];a=(t-v["start"])%T
            def hill(z):
                g1=(z/v["tau1"])**v["m1"];g2=(z/v["tau2"])**v["m2"]
                return g1/(1+g1)/(1+g2)
            # Independent dense scalar golden-section maximization.
            l,r=0.,T
            for _ in range(100):
                a1=l+(r-l)*.3819660112501051;a2=r-(r-l)*.3819660112501051
                if hill(a1)<hill(a2):l=a1
                else:r=a2
            E[n]=v["Ep"]+v["Ea"]*hill(a)/hill((l+r)/2)
        pc=h["Kpc"]*np.exp((sum(y["V_"+n] for n in names)+h["Vextra"]-h["Vpc0"])/h["Phi"])
        error=float(np.max(np.abs(pc-y["Ppc_Heart"])))
        q={n:np.zeros(len(y)) for n in names}
        for b in cfg["modules"]:
            if "from" in b and "to" in b:
                key="Q_"+b["name"]
                for n in names:q[n]+=((b["from"]==n)-(b["to"]==n))*y[key]
        for i in (0,2):
            a,b=names[i:i+2];va,vb=nodes[a],nodes[b]
            sep=va["kappa"]*E[a]+vb["kappa"]*E[b]
            na=E[a]*sep/(E[a]+sep)-va["muAV"]/1333.22*q[names[i|2]]
            nb=E[b]*sep/(E[b]+sep)-vb["muAV"]/1333.22*q[names[(i+1)|2]]
            ra=pc+na*(y["V_"+a]-va["V0"])*(1-va["Ks"]*q[a])
            rb=pc+nb*(y["V_"+b]-vb["V0"])*(1-vb["Ks"]*q[b])
            pa=(ra+na/sep*rb)/(1-na*nb/(sep*sep));pb=rb+nb/sep*pa
            error=max(error,float(np.max(np.abs(pa-y["P_"+a]))),float(np.max(np.abs(pb-y["P_"+b]))))
        if error>1e-6:raise ValueError("Mynard independent pressure mismatch: "+str(error))
        meta["independent_pressure_error_mmHg"]=error
    return dict(status="COMPUTED",command=cmd,input_sha256=hashlib.sha256((ROOT/source).read_bytes()).hexdigest(),
        meta=meta,metrics=vals,AV_net_ml=f.get("AV"))
def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    old=next(r for r in csv.DictReader((ROOT/"validation/val/evidence/literature/metrics.csv").open()) if r["case"]=="ks_full")
    criteria=yaml.safe_load((ROOT/"validation/val/criteria.yaml").read_text())["literature"]
    targets={"ks_full":criteria["ks_full"],"mynard":{"CO_L_min":6.2,"mean_SA":97,"mean_PA":15,"mean_LA":8,"mean_RA":4,"max_LV":141,"max_RV":156,"max_LA":115,"max_RA":110,"EF_LV":.60,"EF_RV":.53}}
    report={"scope":"New implicit implementation; KS fixed-window original input; Mynard 2015 reduced 0D load, not source full circulation","cases":{}}
    for label,(source,beats,grids) in CASES.items():
        r=[run(args.exe,args.out/(label+"_"+str(n)),source,beats,n) for n in grids]
        item={"runs":r}
        if all(x["status"]=="COMPUTED" for x in r):
            item["step_change"]={k:abs(r[1]["metrics"][k]-v) for k,v in r[0]["metrics"].items()}
            item["paper_comparison"]={k:{"paper":v,"computed":r[1]["metrics"][k],"relative_error":r[1]["metrics"][k]/v-1,
                "within_existing_5pct":bool(abs(r[1]["metrics"][k]/v-1)<=criteria["peak_error_pct"]/100) if label=="ks_full" else None} for k,v in targets[label].items()}
            if label=="ks_full":
                item["legacy_fixed_11_beat"]={k:float(old[k]) for k in targets[label]}
        report["cases"][label]=item
        (args.out/"comparison.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print(json.dumps({label:item},allow_nan=False),flush=True)
    # Numerical solver failures are explicitly NOT accepted engineering tests.
    if any(x["status"]!="COMPUTED" for c in report["cases"].values() for x in c["runs"]):
        raise SystemExit("New literature integration failed")
if __name__=="__main__":main()
