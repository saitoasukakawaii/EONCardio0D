"""New hybrid BE solver, original Liang inputs, existing fixed paper criteria."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean
import subprocess

ROOT=Path(__file__).resolve().parents[2]
SPEC=json.loads((ROOT/"validation/next/liang2014_targets.json").read_text(encoding="utf-8"))
BASE=json.loads((ROOT/"validation/next/advanced/liang_baseline.json").read_text(encoding="utf-8"))
def run(exe,out):
    out.mkdir(parents=True,exist_ok=False)
    report={"scope":"New hybrid complementarity BE replay; unchanged original input; no calibration, no phase or pressure adjustment","cases":{}}
    for case,target in SPEC["cases"].items():
        inp=ROOT/"examples"/(case+".yaml")
        dest=out/case;cmd=[str(exe.resolve()),str(inp),str(dest)]
        p=subprocess.run(cmd,text=True,capture_output=True,encoding="utf-8")
        (out/(case+".stdout")).write_text(p.stdout,encoding="utf-8");(out/(case+".stderr")).write_text(p.stderr,encoding="utf-8")
        if p.returncode not in (0,2):raise RuntimeError(case+": "+p.stderr)
        m=json.loads((dest/"summary.json").read_text())
        with (dest/"waveform.csv").open(newline="") as f:raw=list(csv.DictReader(f))
        with (dest/"transport.csv").open(newline="") as f:flows={r["branch"]:float(r["net_ml"]) for r in csv.DictReader(f)}
        def c(name):return [float(r[name]) for r in raw]
        b=SPEC["body_surface_area_m2"];sv=flows["AV"]
        v=dict(CI_L_min_m2=sv*SPEC["heart_rate_bpm"]/1000/b,SV_ml_m2=sv/b,
               LV_Vmax_ml_m2=max(c("V_LV"))/b,LV_Vmin_ml_m2=min(c("V_LV"))/b,
               LA_Pmean_mmHg=mean(c("P_LA")),PA_Pmean_mmHg=mean(c("P_PA")),
               LV_Pmax_mmHg=max(c("P_LV")),LA_Vmax_ml_m2=max(c("V_LA"))/b)
        results=[]
        for k,ref in target.items():
            old=BASE["metrics"][case][k]
            error=(v[k]-ref)/ref
            results.append(dict(metric=k,published=ref,computed=v[k],archived_legacy=old,
                relative_error=error,within_screen=m["converged"] and abs(error)<=SPEC["screen_relative_tolerance"],
                legacy_abs_difference=abs(v[k]-old)))
        # This engineering comparison is a different numerical path, not a
        # claim that the unchanged publication input is verified.
        if not m["converged"] or m["volume_max_drift_ml"]>1e-7 or max(x["legacy_abs_difference"] for x in results)>0.005:
            raise RuntimeError("Hybrid BE reproduction of legacy numerical result failed: "+case)
        report["cases"][case]=dict(input_sha256=hashlib.sha256(inp.read_bytes()).hexdigest(),command=cmd,summary=m,metrics=results)
    result=json.dumps(report,indent=2,allow_nan=False)+"\n";(out/"comparison.json").write_text(result,encoding="utf-8");print(result)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();run(a.exe,a.out)
