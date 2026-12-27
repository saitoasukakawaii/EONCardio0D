"""Check the independent initial-value problem and withdrawal-domain event."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from reference import NODES, PORTS, solve
from thiel_model import Case
from run_study import evaluate

TIMES = np.arange(1,1001)*.001
UNITS = ("vol_ml","p_mmhg","valve_ml_s","other_ml_s","valve_integral_ml","inventory_ml")


def maxabs(a):
    return float(np.max(np.abs(a)))


def metrics(native, ref):
    v,p,q,integrals = [a-b for a,b in zip(native,ref,strict=True)]
    return dict(zip(UNITS,(maxabs(v),maxabs(p),maxabs(q[:,:4]),maxabs(q[:,4:]),
                           maxabs(integrals),maxabs(v.sum(axis=1)))))


def trace(exe, c):
    data = c.model()
    data["sample_every"] = 1000//c.step_us
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/"case.json"
        path.write_text(json.dumps(data),encoding="utf-8")
        cmd = [str(exe.resolve()),str(path),"--out",str(path.parent/"results"),"--energy"]
        completed = subprocess.run(cmd,check=True,text=True,capture_output=True)
        info = json.loads(completed.stdout)
        energy = info["energy"]
        if (abs(info["boundary_net_ml"]-c.dv) > 1e-8 or info["volume_max_residual_ml"] > 1e-6 or
                abs(energy["accounted_error_j"]) > 1e-5 or energy["max_stage_error_w"] > 1e-9):
            raise ValueError(f"Mass or energy discrepancy for {c}")
        with (path.parent/"results"/"case.csv").open(encoding="utf-8",newline="") as file:
            rows = list(csv.DictReader(file))
        def read(keys):
            result = np.array([[float(r[k]) for k in keys] for r in rows])
            if not np.all(np.isfinite(result)):
                raise ValueError("Nonfinite CLI output")
            return result
        if len(rows)!=len(TIMES) or maxabs(read(["time_s"])[:,0]-TIMES)>1e-12:
            raise ValueError("Time grids differ")
        states = (read(["V_"+n for n in NODES]),read(["P_"+n for n in NODES]),
                  read(["Q_"+n for n in PORTS]),
                  .001*np.cumsum(read(["Mean_Q_"+n for n in PORTS[:4]]),axis=0))
        return states,energy["accounted_error_j"]


def verify_short(exe):
    # Early perturbations exercise the equations only, outside the steady protocol.
    rows = []
    for onset,dv in ((.35,25),(.852,-25)):
        ref = solve(TIMES,onset,dv,method="Radau")
        other = solve(TIMES,onset,dv,method="DOP853")
        rows.append(dict(dv=dv,source="DOP853",**metrics(other,ref)))
        for step in (100,50,25,10):
            native,energy = trace(exe,Case(duration=1,step_us=step,onset=onset,dv=dv))
            rows.append(dict(dv=dv,source="RK4",step_us=step,
                             energy_error_j=energy,**metrics(native,ref)))
    return rows


def verify_domain(study):
    rows = []
    for solver in ("DOP853","Radau"):
        t = solve(np.array([50.1]),50,-333,solver,stop=True)
        rows.append(dict(solver=solver,time_s=t))
    if abs(rows[0]["time_s"]-rows[1]["time_s"]) > 1e-6:
        raise ValueError("Independent events disagree")
    t = rows[1]["time_s"]
    for step in (100,50,25):
        row = evaluate(study,Case(dv=-333,step_us=step))
        if (row["status"] != "volume_domain" or row["node"] != "RA" or
                not -1e-6 <= row["stop_s"]-t <= step*1e-6+1e-6):
            raise ValueError(f"Unexpected first volume failure for {step} us")
        rows.append(dict(solver="RK4",step_us=step,time_s=row["stop_s"]))
    return rows


def save(path, keys, rows):
    with path.open("x",encoding="utf-8",newline="") as file:
        writer = csv.DictWriter(file,fieldnames=keys,lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k:format(x,".12g") if isinstance(x,float) else x for k,x in row.items()})


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--exe",type=Path,required=True)
    arg.add_argument("--study",type=Path,required=True)
    arg.add_argument("--out",type=Path,required=True)
    args = arg.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    save(args.out/"short.csv",("dv","source","step_us",*UNITS,"energy_error_j"),verify_short(args.exe))
    save(args.out/"domain.csv",("solver","step_us","time_s"),verify_domain(args.study))


if __name__ == "__main__":
    main()
