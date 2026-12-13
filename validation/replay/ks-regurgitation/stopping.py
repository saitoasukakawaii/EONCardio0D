"""CLI regression for isolated and interrupted convergence in the KS healthy loop."""
import csv
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
# Steps, required returns (None keeps the historical default), limit, stop, final streak.
# The independent 80-beat runs show misses at beats 18 and 19 respectively.
SPECS=[(10000,None,30,17,1),(20000,None,30,17,1),
       (10000,3,18,18,0),(20000,3,18,18,2),(20000,3,19,19,0),
       (10000,3,30,21,3),(20000,3,30,22,3)]


def verify(rows):
    if len(rows)!=len(SPECS):
        raise ValueError("incomplete CLI checks")
    for row,(steps,count,cap,stop,last) in zip(rows,SPECS):
        n=count or 1
        expected=[steps,n,cap,stop,last,0 if last>=n else 2]
        keys="steps required limit cycles streak exit".split()
        err=float(row["error"])
        if (not math.isfinite(err) or err<0 or (err<.001)!=(last>0) or
                [int(row[k]) for k in keys]!=expected):
            raise ValueError(row)
    print("KS CLI: first crossing, reset, truncated streak and three consecutive returns verified")


def run(exe):
    cfg=(HERE.parent/"ks2006b/healthy.yaml").read_text(encoding="utf-8")
    out=ROOT/"results/ks-ar-periods"
    out.mkdir(parents=True,exist_ok=True)
    rows=[]
    with tempfile.TemporaryDirectory() as folder:
        file=Path(folder)/"healthy.yaml"
        for steps,count,cap,_,_ in SPECS:
            text=re.sub(r"(?m)^max_cycles: \d+$","max_cycles: "+str(cap),cfg)
            if count:
                text+="\nstable_cycles: "+str(count)+"\n"
            file.write_text(text,encoding="utf-8")
            proc=subprocess.run([exe,file,"--out",folder,"--steps",str(steps)],
                                capture_output=True,text=True)
            if proc.returncode not in (0,2):
                raise RuntimeError(proc.stderr)
            info=json.loads(proc.stdout)
            if info["converged"]!=(proc.returncode==0) or info["volume_max_drift_ml"]>=1e-7:
                raise ValueError(info)
            rows.append(dict(steps=steps,required=info["required_stable_cycles"],limit=cap,
                             cycles=info["cycles"],streak=info["stable_cycles"],
                             exit=proc.returncode,error=info["beat_error"]))
    verify(rows)
    with (out/"stopping.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,rows[0].keys(),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__=="__main__":
    run(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/"build/eon-cardio0d")
