"""Compare native EON and unmodified svZeroDSolver fixtures to exact steady states."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

import yaml

# One (inlet pressure, outlet pressure, flow) per vessel, in vessel ID order.
# Branches 1,2 in R2 satisfy (P-50)/500 + (P-200)/1500 = 5.
joint = (5+50/500+200/1500)/(1/500+1/1500)
q1,q2 = (joint-50)/500,(joint-200)/1500
CASES = {
    "R_R":[(1100,600,5)],
    "R_steadyPressure":[(1500,1000,5)],
    "R_RCR":[(10500,10000,5)],
    "stenosis_R":[(3600,600,5)],
    "bifurcationR_R1":[(1100,600,5),(600,350,2.5),(600,350,2.5)],
    "bifurcationR_R2":[(joint+1500,joint,5),(joint,50+100*q1,q1),(joint,200+1000*q2,q2)],
    "confluenceR_R":[(6600,6100,5),(8100,6100,10),(6100,1600,15)]
}


def evaluate(args, name):
    root=args.out/name
    root.mkdir(parents=True,exist_ok=True)
    case=Path(__file__).with_name("steady")/(name+".yaml")
    data=yaml.safe_load(case.read_text())
    svinput=args.cases/("steadyFlow_"+name+".json")
    svout=root/"native.csv"
    subprocess.run([args.sv,svinput,svout],check=True,stdout=subprocess.DEVNULL,timeout=45)
    subprocess.run([args.eon,case,"--out",root],check=True,timeout=45,stdout=subprocess.DEVNULL)
    result=json.loads((root/(name+".json")).read_text())
    if not result["converged"] or not result["volume_max_drift_ml"]<1e-6:
        raise ValueError(result)
    with (root/(name+".csv")).open() as src:
        eon=list(csv.DictReader(src))
    with svout.open() as src:
        native=list(csv.DictReader(src))
    if not native or len(eon)!=data["steps_per_cycle"]:
        raise ValueError("Missing waveform")
    expected=CASES[name]
    vessels=json.loads(svinput.read_text())["vessels"]
    if len(vessels)!=len(expected):
        raise ValueError("Unexpected upstream graph")
    def maxdiff(values, target):
        diff=[abs(float(v)-target) for v in values]
        if not diff or not all(x < 1e-5 for x in diff):
            raise ValueError((name,target,diff[-5:],max(diff,default=None)))
        return max(diff)
    e_err=sv_err=0.
    for v in vessels:
        uname=v["vessel_name"]
        src=next(m for m in data["modules"] if m["name"]==uname)
        pin,pout,q=expected[v["vessel_id"]]
        # Time-dependent tests are separate. Use the complete final EON
        # cycle and the steady-state endpoint of the unmodified sv fixture.
        last=[r for r in native if r["name"]==uname][-1]
        for col,key,target in [("P_"+src["from"],"pressure_in",pin),
                               ("P_"+src["to"],"pressure_out",pout),
                               ("Q_"+uname,"flow_in",q),("Q_"+uname,"flow_out",q)]:
            e_err=max(e_err,maxdiff([r[col] for r in eon],target))
            sv_err=max(sv_err,maxdiff([last[key]],target))
    print("STEADY",name,len(vessels),e_err,sv_err,result["volume_max_drift_ml"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for option in ("--cases","--eon","--sv","--out"):
        p.add_argument(option,type=Path,required=True)
    args=p.parse_args()
    for case in CASES:
        evaluate(args,case)
