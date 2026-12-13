"""Diagnostic comparison of unchanged topology examples to Liang 2014 Table 2.

No fit, no pressure offset, no shift, no claim of exact author inventory.
The predeclared targets and threshold are in liang2014_targets.json.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
from statistics import mean

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SPEC=json.loads((HERE/"liang2014_targets.json").read_text(encoding="utf-8"))

def main(build,out):
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    exe=next((p.resolve() for p in (build/"eon-cardio0d",build/"Release"/"eon-cardio0d.exe",build/"eon-cardio0d.exe") if p.is_file()),None)
    if exe is None: raise FileNotFoundError(build)
    all_results={}
    for case,targets in SPEC["cases"].items():
        inp=ROOT/"examples"/(case+".yaml")
        command=[str(exe),str(inp),"--out",str(out),"--diagnostics"]
        proc=subprocess.run(command,text=True,encoding="utf-8",capture_output=True)
        (out/(case+".stdout.txt")).write_text(proc.stdout,encoding="utf-8")
        (out/(case+".stderr.txt")).write_text(proc.stderr,encoding="utf-8")
        if proc.returncode not in (0,2): raise RuntimeError(proc.stderr)
        s=json.loads(proc.stdout)
        with (out/(case+".csv")).open(newline="",encoding="utf-8") as fp:
            raw=list(csv.DictReader(fp))
        bsa=SPEC["body_surface_area_m2"]
        def col(n):return [float(z[n]) for z in raw]
        result=dict(CI_L_min_m2=s["CO_L_min"]/bsa,SV_ml_m2=s["AV_ml_per_beat"]/bsa,
                    LV_Vmax_ml_m2=max(col("V_LV"))/bsa,LV_Vmin_ml_m2=min(col("V_LV"))/bsa,
                    LA_Pmean_mmHg=mean(col("P_LA")),PA_Pmean_mmHg=mean(col("P_PA")),
                    LV_Pmax_mmHg=max(col("P_LV")),LA_Vmax_ml_m2=max(col("V_LA"))/bsa)
        metrics=[]
        for key,ref in targets.items():
            error=(result[key]-ref)/ref
            metrics.append(dict(metric=key,reference=ref,computed=result[key],relative_error=error,
                within_diagnostic_screen=bool(s["converged"] and abs(error)<=SPEC["screen_relative_tolerance"])))
        qpa=mean(col("Q_PA"))
        qs=mean(col("Q_SVC")); qi=mean(col("Q_IVC"))
        all_results[case]=dict(command=command,input_sha256=hashlib.sha256(inp.read_bytes()).hexdigest(),
            returncode=proc.returncode,converged=s["converged"],cycles=s["cycles"],
            periodic_error=s["beat_error"],volume_initial_ml=s["volume_initial_ml"],
            volume_max_drift_ml=s["volume_max_drift_ml"],metrics=metrics,
            unscored=dict(P_SVC_mean_mmHg=mean(col("P_SVC")),P_IVC_mean_mmHg=mean(col("P_IVC")),
                P_AO_mean_mmHg=mean(col("P_AO")),reference=SPEC["unscored_reference"][case],
                Q_SVC_mean_ml_s=qs,Q_IVC_mean_ml_s=qi,Q_PA_mean_ml_s=qpa,
                pulmonary_systemic_flow_difference_ml_s=qpa-qs-qi,
                LV_stroke_volume_ml=max(col("V_LV"))-min(col("V_LV"))))
    report=dict(scope="Diagnostic existing model comparison; source initialization and location conventions unresolved",
                threshold=SPEC["screen_relative_tolerance"],cases=all_results)
    data=json.dumps(report,indent=2,allow_nan=False)+"\n"
    (out/"screen.json").write_text(data,encoding="utf-8")
    print(data)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    main(a.build,a.out)
