"""Offline checks. Standard library only. Optional full native replay."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from analysis import DATA, bound, key, measured, rows, summary, unique, volume_checks
from thiel_model import Case, CENTRE, GRID, HERE, panels


def check(condition, message):
    if not condition:
        raise ValueError(message)


def near(a,b,tol,what):
    check(abs(a-b) <= tol, f"{what} has {a}, expected {b} within {tol}")


def archive():
    digest = hashlib.sha256()
    for path in [HERE/"protocol.md",HERE/"bolus.json",*sorted(DATA.glob("*.csv"))]:
        digest.update(path.name.encode()+b"\0"+path.read_bytes().replace(b"\r\n",b"\n"))
    check(digest.hexdigest()=="8a07670b4f4adeb736e8dd27b8484235ae692783bd4bf0c406ffea5c53f0e0a2",
          "Changed primary plan, example or archived data")
    check(json.loads((HERE/"bolus.json").read_text(encoding="utf-8"))==Case(dv=150).model(),
          "The example does not match the generated input")
    figure = rows("figure3")
    check([(x["variable"],x["panel"],key(x)) for x in figure] ==
          [(v,i+1,k) for v in ("map","co") for i,k in panels()], "Panel coverage")
    check(len(figure)==294 and sorted(measured(figure))==GRID and len(GRID)==127,
          "Missing or duplicate location")
    s = summary()
    for var in ("map","co"):
        meta = s["raster"][var]
        check(meta["flags"]=={"read":147} and meta["duplicate_triples"]==19,"Raster status")
    check(s["raster"]["co"]["contour"]["low"]>0 and
          .17<s["raster"]["co"]["contour"]["mae"]<.20, "Missing colour / contour discrepancy")
    check(s["figure_joint_region"]==0, "Figure grid joint region")
    for name,source,rate,settled in (("primary","primary",70,95),("adjusted","adjusted",70,100),
                                     ("hr60","rate",60,88),("hr85","rate",85,88)):
        data = unique([x for x in rows(source) if x["hr"]==rate])
        check(sorted(data)==GRID, name+" grid")
        numerical = s[name]["numerics"]
        check(numerical["counts"]==dict(settled=settled,volume_domain=127-settled) and
              numerical["nodes"]=={"RA":127-settled},name+" domain failures")
        check(max(numerical["dose"],numerical["residual"]) < 1e-5, name+" inventory")
        for k,x in data.items():
            if x["status"]=="volume_domain":
                check(x["stop_s"]>50 and x["invalid_ml"]<0 and "map" not in x and
                      "co" not in x and k[2]<0, name+" censored observation")
                continue
            check(abs(x["map_change"])<=.1 and abs(x["co_change"])<=.01 and
                  abs(x["pre_map_change"])<=.1 and abs(x["pre_co_change"])<=.01, "Unsettled row")
            check(bound(x["map"],x["co"],x["r"])[1] <= x["stressed"]+x["dv"]+.05,
                  "Native solution incompatible with the inventory bound")
    check(s["matched_n"]==94 and s["centre"]["adjusted"]["stressed"]==774,
          "Calibration and matched subset")
    check([(x["systemic"],x["full"]) for x in s["inventory"]]==[(23,41),(9,17),(4,13)],
          "Conditional bounds")
    chosen = [x for x in rows("fit") if x["chosen"]]
    check(len(chosen)==1 and chosen[0]["stressed"]==774,"Centre-only adjustment")
    near(chosen[0]["computed_map"],s["centre"]["adjusted"]["map"],1e-7,"Centre check")
    for ref in s["refinement"].values():
        check(ref["total"]==11 and ref["failed"]==3 and ref["settled"]==8 and
              ref["map"]<.5 and ref["co"]<.03 and ref["max_stop_difference_s"]<=.000101,
              "Refinement including domain failure")
    for name in ("origin","slow"):
        check(s[name]["counts"]==dict(volume_domain=14,settled=29),name+" diagnostic")
    check(s["translation_vs_primary"]["n"]==8 and s["translation_vs_primary"]["map"]<.001 and
          s["slow_vs_translation"]["n"]==29 and s["slow_vs_translation"]["co"]<.001,
          "Change of coordinates or source shape")
    check(len(s["timing"])==4 and all(x.get("node")=="RA" for x in s["timing"]),"Pulse phases")
    for r in rows("short"):
        check(r["inventory_ml"]<1e-6 and r["vol_ml"]<.001 and r["p_mmhg"]<.005 and
              r["valve_integral_ml"]<.001, "Pressure coordinate comparison")
    check(max(x["valve_ml_s"] for x in rows("short"))>9, "Endpoint sensitivity must remain visible")
    times = [x["time_s"] for x in rows("domain")]
    check(len(times)==5 and max(times)-min(times)<.0001, "RA crossing")
    print("Thiel 2026 | 127 inputs, 95 settled, 32 primary domain failures, contour discrepancy retained")


def smoke(exe,study):
    # Calculate the last two beats independently from full CLI rows at
    # a noninteger period/step ratio. Short run only for software testing.
    c = Case(duration=4,onset=2,dv=150)
    model = c.model()
    model["sample_every"] = 1
    expected = c.run(study)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder/"check.json"
        source.write_text(json.dumps(model),encoding="utf-8")
        p = subprocess.run([str(exe.resolve()),str(source),"--out",str(folder/"out"),"--energy"],
                           text=True,capture_output=True,check=True)
        result = json.loads(p.stdout)
        signal, = result["absolute_inputs"]
        check(signal["name"]=="SVN" and signal["kind"]=="injection","Missing absolute input")
        for value in (signal["applied_net_ml"],signal["requested_net_ml"],result["boundary_net_ml"],
                      expected["dose_ml"]):
            near(value,c.dv,1e-7,"Input volume")
        check(expected["max_residual_ml"]<1e-6 and result["volume_max_residual_ml"]<1e-6 and
              abs(result["energy"]["accounted_error_j"])<1e-5,"Short mass or energy error")
        start = c.duration-120/c.hr
        time,previous,pressure,volume = 0,None,0,0
        with (folder/"out"/"check.csv").open(encoding="utf-8",newline="") as file:
            for row in csv.DictReader(file):
                t,pa = float(row["time_s"]),float(row["P_AO"])
                if t>start:
                    a = max(start,time)
                    left = previous+(pa-previous)*((a-time)/(t-time))
                    pressure += (t-a)*(left+pa)/2
                    volume += (t-a)*float(row["Mean_Q_AV"])
                time,previous = t,pa
        near(pressure/(time-start),expected["post"]["map"],1e-8,"Time-mean aortic pressure")
        near(.06*volume/(time-start),expected["post"]["co"],1e-8,"Mean valve flow")
    print("Short native interval, clipped two-beat reduction, input and energy passed")


def full(exe,study,jobs):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for script,extra in (("run_study",[]),("centre_fit",["--figure",str(DATA/"figure3.csv")]),
                             ("counterfactual",[])):
            subprocess.run([sys.executable,"-B",str(HERE/(script+".py")),"--exe",str(study.resolve()),
                            "--out",str(folder),"--jobs",str(jobs),*extra],check=True)
        for name in ("primary","rate","refine","fit","adjusted","adjusted_refine","origin","slow","timing"):
            saved,actual = rows(name),rows(name,folder)
            check(len(saved)==len(actual),name+" length")
            for i,(a,b) in enumerate(zip(saved,actual)):
                check(a.keys()==b.keys(),name+" fields")
                for k,v in a.items():
                    if isinstance(v,float):
                        tol = 1e-5 if k=="invalid_ml" else 1e-6
                        near(b[k],v,tol,f"{name} row {i+1} {k}")
                    else:
                        check(v==b[k],name+" "+k)
        p = subprocess.run([str(exe.resolve()),str(HERE/"bolus.json"),"--out",str(folder/"cli"),"--energy"],
                           text=True,capture_output=True,check=True)
        info = json.loads(p.stdout)
        near(info["boundary_net_ml"],150,1e-7,"100 second injection")
        check(info["total_steps"]==1000000 and info["samples"]==10000 and
              abs(info["energy"]["accounted_error_j"])<1e-5,"Full CLI")
    print("Full model replay, adjustment, diagnostics and 100 s CLI passed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe",type=Path,required=True)
    ap.add_argument("--study",type=Path,required=True)
    ap.add_argument("--full",action="store_true")
    ap.add_argument("--jobs",type=int,default=2)
    args = ap.parse_args()
    archive()
    smoke(args.exe,args.study)
    if args.full:
        full(args.exe,args.study,args.jobs)
