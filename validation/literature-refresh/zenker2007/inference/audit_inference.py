"""Recompute panel scores and check numerical coverage without scientific dependencies."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import subprocess

from design import (ANSWERS, BALANCE_LIMIT, COLOR_LIMIT, COLOR_SHA, COLUMNS, HERE, OBS,
                    ORDER_LIMIT, PANELS, PA_LIMIT, PRIOR, SD, SOURCES, TOOLBOX, TV_LIMIT,
                    VARIANTS, crosscheck, ranges, require)


def near(a,b,eps=1e-11):
    require(math.isfinite(a) and math.isfinite(b) and abs(a-b)<=eps,(a,b,eps))


def finite(data):
    if isinstance(data,float):
        require(math.isfinite(data),"Nonfinite result")
    elif isinstance(data,list):
        for row in data:
            finite(row)
    elif isinstance(data,dict):
        for value in data.values():
            finite(value)


def read(root,name):
    obj = json.loads((root/(name+".json")).read_text(encoding="utf8"))
    finite(obj)
    return obj


def score(reference,run,record):
    x,y = ([v for row in block for v in row] for block in (reference,run))
    n,m = sum(x),sum(y)
    require(n>0 and m>0 and len(x)==len(y)==2500,"Empty panel")
    mae = sum(abs(a-b) for a,b in zip(x,y))/(2500*63)
    distance = math.fsum(abs(a/n-b/m) for a,b in zip(x,y))/2
    near(mae,record["mae"])
    near(distance,record["tv"])
    require(record["passed"] is (mae<=COLOR_LIMIT and distance<=TV_LIMIT),"Panel screening")


def check_panels(root,base,local):
    require(base["colors"]==COLOR_SHA and local["toolbox_sha256"]==TOOLBOX,"References")
    colors = crosscheck()
    direct = crosscheck(root/"computed.csv",base["computed_sha256"])
    smooth = crosscheck(root/"smoothed.csv",local["computed_sha256"])
    require(set(base["panels"])==set(PANELS),"Missing panel")
    for code in SOURCES:
        for variant in VARIANTS:
            a = base["display_ranges"][code][variant]
            require(len(a)==4,"Display axes")
            for x,y in zip(a,ranges(code,variant)):
                near(x,y)
    failures = []
    for label in PANELS:
        reference = colors[label]
        values = base["panels"][label]
        require(set(values)==set(VARIANTS),"Coordinate coverage")
        score(reference,direct[label],values["median"])
        if not values["median"]["passed"]:
            failures.append(label)
        for variant in VARIANTS:
            entry = local["scenarios"][label[:2]+"-"+variant]
            width = 50 if variant=="center" else 51
            require(entry["weights"]==width**2 and 0<entry["minimum"]<=entry["bandwidth"]+1e-14
                    and entry["loss"]<=entry["upper_boundary_loss"]+1e-10 and
                    0<=entry["neighbor_relative"]<1e-10 and 0<=entry["direct_relative"]<1e-10,
                    "Local bandwidth")
            comparison = entry["panels"][label]
            for item in (values[variant],comparison["local"],comparison["plus_one_percent"]):
                a,b = item["mae"],item["tv"]
                require(0<=a<=1 and 0<=b<=1 and
                        item["passed"] is (a<=COLOR_LIMIT and b<=TV_LIMIT),"Panel metrics")
            if variant=="median":
                score(reference,smooth[label],comparison["local"])
                require(comparison["local"]["passed"],"Local sensitivity changed for "+label)
            if label[-1] in "12":
                require(comparison["local"]==values[variant],"Smoothing before the second update")
    require(failures==["5A3","6B3"],"Primary screening changed")


def check_grid(report,n):
    require(len(report["observations_sha256"])==64,"Observation digest")
    steps = report["steps"]
    require(steps["samples"]==n and 0<=steps["ledger"]<=BALANCE_LIMIT and
            0<=steps["trajectories"]<=steps["total"] and 0<=steps["depth"]<=16,"Step evidence")
    if "splits" in report:
        checks = report["splits"]
        require(len(checks)==steps["trajectories"] and sum(x["splits"] for x in checks)==steps["total"]
                and max((x["depth"] for x in checks),default=0)==steps["depth"],"Missing splits")
        for x in checks:
            require(len(x["native"])==len(x["dop853"])==len(x["parameters"])==2,"Split dimensions")
            for actual,ref in zip(x["native"],x["dop853"]):
                near(actual,ref,PA_LIMIT)


def distributions(report,tail=False):
    indexed = {}
    for row in report["quadrature"]:
        kind = "normal" if tail else row["prior"]
        key = (kind,row["sd"],row["observation"])
        require(key not in indexed,"Repeated observation")
        indexed[key] = row
        require(0<=row["p_weak"]<=1 and 0<=row["p_low"]<=1 and -1<=row["correlation"]<=1,
                "Invalid marginal")
        require(len(row["mean"])==len(row["interval90"])==2,"Mean dimensions")
        limits = ((2825,6825),(0,2)) if kind=="uniform" else (
            ((625,10825),(0,4)) if tail else ((825,8825),(0,3)))
        for j,(lo,hi) in enumerate(limits):
            a,b = row["interval90"][j]
            require(lo<=a<b<=hi and lo<=row["mean"][j]<=hi,"Distribution bounds")
            if row["map"] is None:
                require(kind=="uniform" and key[-1]=="prior","Missing maximum density point")
            else:
                require(lo<=row["map"][j]<=hi,"Maximum density bounds")
        if key[-1]=="prior" and kind=="uniform":
            near(row["mean"][0],4825.,1e-7)
            near(row["mean"][1],1.)
            near(row["p_weak"],.05)
            near(row["p_low"],.25)
    kinds = ("normal",) if tail else PRIOR
    require(set(indexed)=={(k,s,o) for k in kinds for s in SD for o in OBS},"Coverage")
    return indexed


def check_quadrature(base,finer,tail):
    check_grid(base,165600)
    check_grid(finer,306000)
    check_grid(tail,73080)
    require(finer["new_samples"]==140400,"Refinement")
    original = distributions(base)
    dense = distributions(finer)
    extra = distributions(tail,True)
    for key,r in original.items():
        require(0<=r["order_tv"]<=ORDER_LIMIT and 0<=r["steady_tv"]<=1 and 0<=r["grid_tv"]<=1,
                "Probability distance")
        q = dense[key]
        for i in range(2):
            near(q["mean"][i]-r["mean"][i],q["shift"][i])
        require(0<=q["tv"]<=1 and 0<=q["narrowest"]<=q["first_band"]<=q["p_weak"]
                and 0<=q["first_cell"]<=1,"Weak branch")
        if key[-1]=="prior":
            require(q["positive"] is None,"Prior cannot use observations")
        else:
            subset = q["positive"]
            require(0<=subset["nonpositive"]<1 and len(subset["mean"])==2,"Conditioned coverage")
        if key in extra:
            x = extra[key]
            for i in range(2):
                near(x["mean"][i]-r["mean"][i],x["shift"][i])
            near(x["p_weak"]-r["p_weak"],x["delta_weak"])
            near(x["p_low"]-r["p_low"],x["delta_low"])
            alpha,z = tail["prior_outside"],x["scaled_evidence"]
            require(0<alpha<base["prior_tail"]<1 and 0<z<=1 and 0<=x["additional_mass"]<=1,
                    "Prior support")
            near(x["remaining_mass_bound"],alpha/(alpha+(1-alpha)*z))


def check_integrators(base,finer,saturation):
    require(base["limits"]==dict(color=COLOR_LIMIT,tv=TV_LIMIT,pressure=PA_LIMIT,
            ledger=BALANCE_LIMIT,order=ORDER_LIMIT),"Criteria changed")
    require(base["reference"]["samples"]==len(ANSWERS)==104,"Reference design")
    for step in ("20","40"):
        test = base["reference"][step]
        require(len(test["peak"])==len(test["index"])==2 and 0<=test["ledger"]<=BALANCE_LIMIT
                and all(0<=x<=PA_LIMIT for x in test["peak"]) and
                all(0<=i<len(ANSWERS) for i in test["index"]),"Pressure reference")
    require(set(finer["panels"])=={"5A3","6B3"},"Missing time-step check")
    for label,entry in finer["panels"].items():
        require(entry["changed"]==0 and 0<=entry["max_pressure"]<PA_LIMIT,"Changed colors")
        for field in ("mae","tv"):
            near(entry[field],base["panels"][label]["median"][field])
    require(len(base["endpoints"])==2,"Observation count")
    for entry in base["endpoints"]:
        near(abs(entry["steady"]-entry["finite"]),entry["maximum"])
        require(0<=entry["p99"]<=entry["maximum"] and 0<entry["above_limit"]<=165600,
                "Steady approximation summary")
    require([x["volume"] for x in saturation]==[3400.,3566+2/3,3700.,3825.,4825.,6000.,6825.],
            "Saturation coverage")
    for row in saturation:
        threshold = max(row["limits_20"][-1],row["limits_40"][-1])
        probes = row["same_observations_for"]
        require(len(probes)==3 and threshold<probes[0]<probes[1]<probes[2] and
                len(row["peak_error"])==2 and 0<=max(row["peak_error"])<PA_LIMIT,
                "Saturation plateau")


def test_native(exe,finer,saturation):
    args = [exe,"challenge","text_s1","20"]
    for line in ("","\n","3700\n","3700 -1\n","3700 nan\n","3700 0.4 1\n","-10 0.2\n"):
        run = subprocess.run(args,input=line,capture_output=True,text=True)
        require(run.returncode==1 and run.stderr and not run.stdout,"Invalid parameter pair")
    samples = [(row["parameters"],row["dop853"]) for row in finer["splits"]]
    samples += [((r["volume"],c),r["pressure"]) for r in saturation for c in r["same_observations_for"]]
    raw = "".join(f"{a:.17g} {b:.17g}\n" for (a,b),_ in samples)
    response = subprocess.check_output(args,input=raw,text=True)
    rows = list(csv.DictReader(io.StringIO(response)))
    require(len(rows)==len(samples) and ",".join(rows[0])==COLUMNS,"Live observations")
    for r,((t,c),p) in zip(rows,samples):
        near(float(r["initial_ml"]),t)
        near(float(r["c"]),c)
        near(float(r["pa_240"]),p[0],PA_LIMIT)
        near(float(r["pa_480"]),p[1],PA_LIMIT)
        require(0<=float(r["max_residual_ml"])<=BALANCE_LIMIT and
                0<=int(r["max_depth"])<=16 and int(r["splits"])>=int(r["max_depth"]),"Native ledger")


def check(root,exe=None):
    base,local,finer,tail,saturation = [read(root,name) for name in
                                      ("results","smoothing","refinement","tails","saturation")]
    check_panels(root,base,local)
    check_quadrature(base,finer,tail)
    check_integrators(base,finer,saturation)
    if exe:
        test_native(exe,finer,saturation)
    print("Zenker two-observation inverse | 28 distributions, 306000 refined and 73080 additional nodes")
    print("Displayed colors | 14/16 direct, 16/16 local | retained failures 5A3, 6B3")
    return base,local,finer,tail,saturation


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path,nargs="?",default=HERE/"evidence")
    parser.add_argument("--exe",type=Path)
    args = parser.parse_args()
    check(args.evidence,args.exe.resolve() if args.exe else None)
