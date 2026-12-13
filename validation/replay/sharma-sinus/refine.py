"""Pressure-selected sensitivity case. Retain both coarse discrepancies and fine-grid errors."""
import csv
import json
import subprocess
import numpy as np
import yaml
from diagnose import HERE, ROOT, OUT, stiff, features, rmse
from independent import propagate
from curves import compare


def run(n, points):
    cfg = yaml.safe_load((HERE/"pressure_fit.yaml").read_text())
    av = next(x for x in cfg["modules"] if x["name"]=="AV")
    source=HERE/"pressure_fit.yaml"
    if n!=cfg["steps_per_cycle"]:
        source=OUT/f"explore_{n}.yaml"
        cfg["steps_per_cycle"]=n
        source.write_text(yaml.safe_dump(cfg,sort_keys=False))
    result=subprocess.run(["build/eon-cardio0d",source,"--out",OUT],capture_output=True,text=True)
    if result.returncode not in [0,2]:
        raise RuntimeError(result.stderr)
    metadata=json.loads(result.stdout)
    if metadata["cycles"]!=30 or metadata["volume_max_drift_ml"]>=1e-7:
        raise ValueError(metadata)
    path=OUT/(source.stem+".csv")
    with path.open() as f:
        keys=f.readline().strip().split(",")
        raw=np.loadtxt(f,delimiter=",")
    if raw.shape!=(n,len(keys)) or not np.isfinite(raw).all():
        raise ValueError(path)
    wave=dict(zip(keys,raw.T))
    r=features(source.stem,wave,points)
    ref,stats=stiff.integrate(wave,True,"Radau",av_vortex=av["Kv"])
    end=next(t for v,event,t in stats["events"] if v=="AV" and event=="closed")
    d=ref["P_AO"]-wave["P_AO"]
    matrix=propagate(path)
    obs=yaml.safe_load((ROOT/"validation/val/readings.yaml").read_text())["sharma"]
    errors=[]
    compare(source.stem,obs,path,errors,[])
    scores={v["channel"]:v["nrmse_pct"] for v in errors}
    row=[n,r[6],r[8],r[10],r[11],r[12],r[13],r[5],1000*end,rmse(d),max(abs(d)),matrix[6],
         wave["Mean_Q_AV"].mean(),*[scores[k] for k in ("P_LV","V_LV","Q_AV","PV_phase")],
         int(r[-1]),int(max(abs(d))<=.05 and abs(1000*end-r[5])<=.1)]
    print("REFINE",",".join(map(str,row)))
    return row


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/"refine.csv").open("w") as file,(OUT/"observed.csv").open("w") as landmarks:
        w = csv.writer(file)
        w.writerow("steps rmse local_rmse T_ms lag_ms worst_ms rise EON_ms Radau_ms Radau_rmse Radau_max expm_max net P_err V_err Q_err PV_err figure_screen numerical_screen".split())
        points=csv.writer(landmarks)
        points.writerow("case region phase_s paper_mmHg eon_mmHg difference_mmHg".split())
        rows=[run(n,points) for n in (20000,40000,80000)]
        w.writerows(rows)
        if not all(r[-1] and r[-2] for r in rows[1:]):
            raise ValueError("Refined step differs from Radau or figure")
        if abs(rows[1][12]-rows[2][12])>.1:
            raise ValueError("Net stroke volume refinement")
