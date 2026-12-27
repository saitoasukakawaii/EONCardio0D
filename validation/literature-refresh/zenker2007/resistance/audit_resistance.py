"""Standard-library audit of the three-parameter calculation and Figure 7."""
import argparse
from collections import defaultdict
import csv
import io
import itertools
import json
import math
from pathlib import Path
from statistics import mean, stdev
import subprocess

from trial import (AXES, BALANCE_LIMIT, BINS, CHECKS, COLUMNS3, FRACTION, GRIDS, HERE, LEVELS,
                   OBS, PA_LIMIT, PIXEL_SHA, PIXELS, SD_R, STIFF, picture, project, require, support)
from design import TOOLBOX
import bounds


def near(x,y,tol=1e-11):
    require(abs(x-y)<=tol,f"{x} differs from {y} by more than {tol}")


def read(root,name):
    obj = json.loads((root/(name+".json")).read_text(encoding="utf8"))
    def finite(o):
        if isinstance(o,dict):
            return all(map(finite,o.values()))
        if isinstance(o,list):
            return all(map(finite,o))
        return not isinstance(o,float) or math.isfinite(o)
    require(finite(obj),"Invalid numeric evidence")
    return obj


def table(root,name):
    with (root/(name+".csv")).open(encoding="ascii",newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows)>0 and all(None not in row and None not in row.values() for row in rows),
            "Incomplete table "+name)
    return rows


def controls(root):
    rows = table(root,"controls")
    require(len(rows)==len(CHECKS+STIFF),"Pressure controls")
    for row,params in zip(rows,CHECKS+STIFF):
        values = {k:float(v) for k,v in row.items()}
        require(tuple(values[k] for k in "Tcr")==params,"Pressure inputs")
        for n in ("20","40"):
            require(0<=values["residual_"+n]<=BALANCE_LIMIT,"Control ledger")
            for t in ("240","480"):
                near(values["pa"+t+"_"+n],values["pa"+t+"_reference"],PA_LIMIT)
    return rows


def families(root):
    bounds.verify()
    rows = [{k:float(v) for k,v in r.items()} for r in table(root,"families")]
    require(len(rows)==17 and all(math.isfinite(v) for r in rows for v in r.values()),"Families")
    first = rows[0]
    require(first["post"]==30 and tuple(first[k] for k in "Tcr")==bounds.NEAR,"Near boundary")
    require(bounds.RADIUS<math.hypot(first["steady_before"]-25,first["steady_after"]-30)<5.68,
            "Steady boundary witness")
    for r in rows:
        for t,target in (("240",25),("480",r["post"])):
            if r is not first:
                near(r["pa"+t],target,PA_LIMIT)
            for n in ("20","40"):
                near(r["pa"+t+"_"+n],r["pa"+t],PA_LIMIT)
    for obs,rs in bounds.TARGETS.items():
        group = [x for x in rows if x["post"]==obs]
        require(tuple(x["r"] for x in group)==rs,"Resistance witnesses")
        for t in ("240","480"):
            hr = [x["bpm"+t] for x in group]
            flow = [x["co"+t] for x in group]
            require(max(hr)-min(hr)<.00027 and min(flow)>0 and max(flow)>2*min(flow),
                    "Output separation")
            if obs==40:
                near(max(flow)/min(flow),20.,.01)
    return rows


def points(root,prior,method):
    groups = {k:{} for k in LEVELS}
    for row in table(root,prior+"-"+method):
        index = tuple(int(row[k]) for k in "ijk")
        group = groups[row["panel"]]
        require(index not in group and 4<=index[0]<=50 and min(index)>=0 and max(index)<=50,
                "Duplicate or out-of-range coordinate")
        value = float(row["probability"])
        require(0<value<1,"Invalid probability")
        group[index] = value
    return groups


def components(group):
    unvisited = set(group)
    result = []
    while unvisited:
        front = [unvisited.pop()]
        total = 0.
        nodes = 0
        while front:
            i,j,k = front.pop()
            total += group[i,j,k]
            nodes += 1
            for a in itertools.product(range(i-1,i+2),range(j-1,j+2),range(k-1,k+2)):
                if a in unvisited:
                    unvisited.remove(a)
                    front.append(a)
        result.append((total,nodes))
    return sorted(result,reverse=True)


def coverage(source,target,stats):
    # Bin only the target. A 10-pixel disk fits in a 3x3 block.
    bins = defaultdict(list)
    for x,y in target:
        bins[int(x//10),int(y//10)].append((x,y))
    n5,n10 = 0,0
    for x,y in source:
        u,v = int(x//10),int(y//10)
        best = 101.
        for i in range(u-1,u+2):
            for j in range(v-1,v+2):
                for a,b in bins.get((i,j),()):
                    dist = (a-x)**2+(b-y)**2
                    if dist<best:
                        best = dist
                    if best<=25:
                        break
                if best<=25:
                    break
            if best<=25:
                break
        n5 += best<=25
        n10 += best<=100
    require((n5,n10,len(source))==(stats["within5"],stats["within10"],stats["count"]),
            "Projected support counts")


def cloud(key,group,pixels,score):
    t,c,r = picture(.5)
    visible = []
    invisible = 0.
    for (i,j,k),value in group.items():
        param = t[i-4],c[j],r[k]
        if 3000<=param[0]<=7500 and param[1]<=2.5 and param[2]<=2:
            visible.append(project(key,*param))
        else:
            invisible += value
    require(len(group)==score["nodes"],"Point count")
    near(math.fsum(group.values()),score["mass"])
    near(invisible,score["invisible"])
    near(min(group.values()),score["threshold"])
    require(sum(x==score["threshold"] for x in group.values())==score["ties"],"Threshold ties")
    near(max(group.values()),score["max"])
    islands = components(group)
    require(len(islands)==len(score["components"]),"Component count")
    for (mass,count),item in zip(islands,score["components"]):
        near(mass,item["mass"])
        require(count==item["nodes"],"Component size")
    coverage(pixels,visible,score["from_image"])
    coverage(visible,pixels,score["to_image"])


def ledger(record,count):
    require(record["points"]==count and 0<=record["residual_ml"]<=BALANCE_LIMIT and
            0<=record["pair_defect_ml"]<=2e-10,
            "Incomplete grid or invalid volume inventory")
    require(0<=record["depth"]<=16 and
            0<=max(record["relaxation"],record["other"])<=record["step_splits"]<=count and
            record["step_splits"]<=record["relaxation"]+record["other"],"Step accounting")


def panels(root,report):
    require(report["pixels"]==PIXEL_SHA and report["toolbox"]==TOOLBOX and
            set(report["variants"])==set(GRIDS),"Figure provenance")
    pixels = support()
    for variant,q in GRIDS.items():
        entry = report["variants"][variant]
        ledger(entry["ledger"],47*51*51)
        for limits,axis in zip(entry["ranges"],picture(q)):
            near(limits[0],axis[0])
            near(limits[1],axis[-1])
        for prior in SD_R:
            family = entry["scores"][prior]
            kde = family["kernel"]
            require(kde["ranks"]==364 and 0<=kde["relative_error"]<1e-9 and
                    0<kde["minimum"]<=kde["bandwidth"]+1e-12<kde["upper"],"KDE check")
            for method in ("local","direct"):
                scores = family[method]
                if variant=="median":
                    groups = points(root,prior,method)
                for key in AXES:
                    s = scores[key]
                    require(1<=s["ties"]<=s["nodes"] and
                            .95<=s["mass"]<=.95+s["threshold"]*s["ties"]+1e-10 and
                            0<s["threshold"]<=s["max"]<1,"Cutoff mass")
                    require(s["from_image"]["count"]==PIXELS[key] and
                            0<s["to_image"]["count"]<=s["nodes"],"Support size")
                    passed = True
                    for d in (s["from_image"],s["to_image"]):
                        require(0<=d["within5"]<=d["within10"]<=d["count"] and
                                0<=d["p95"]<=d["maximum"],"Distance bounds")
                        passed &= d["within5"]>=FRACTION*d["count"]
                    require(s["passed"]==passed,"Projection classification")
                    if variant=="median":
                        cloud(key,groups[key],pixels[key],s)
                        expected = prior=="archive" and (method=="local" or key=="C")
                        require(passed==expected,"Changed reported result")

def marginal(rows,cut,column,record):
    data = [(float(row["center"]),float(row["width"]),float(row[column])) for row in rows]
    require(all(0<=w<=1 and step>0 for _,step,w in data),"Marginal distribution")
    near(math.fsum(w for _,_,w in data),1.)
    near(math.fsum(x*w for x,_,w in data),record["mean"],1e-8)
    near(math.fsum(w*min(1,max(0,.5+(cut-x)/d)) for x,d,w in data),record["event"])
    for q,expected in zip((.05,.95),record["interval"]):
        cumulative = 0.
        for x,d,w in data:
            if cumulative+w>=q:
                near(x+d*((q-cumulative)/w-.5),expected,1e-7)
                break
            cumulative += w
        else:
            raise ValueError("Missing marginal quantile")


def integral(root,report,pictures):
    rows = table(root,"marginals")
    axes = {}
    for axis,bins in zip("Tcr",BINS):
        items = [r for r in rows if r["axis"]==axis]
        expected = [(a+(i+.5)*(b-a)/n,(b-a)/n) for a,b,n in bins for i in range(n)]
        require(len(items)==len(expected),"Missing marginal")
        for (center,width),row in zip(expected,items):
            near(center,float(row["center"]))
            near(width,float(row["width"]))
        axes[axis] = items
    require(len(rows)==345,"Unexpected axis")
    ledger(report["ledger"],1215000)
    for name in SD_R:
        study = report["prior"][name]
        tail = study["omitted"]
        near(tail["low"]+tail["high"]+tail["covered"],1.)
        for key in OBS:
            scene = study["outcomes"][key]
            z = scene["likelihood"]
            require(0<z<=1 and 0<=scene["order_tv"]<=1e-12,"Joint likelihood")
            alpha = tail["high"]+tail["low"]*(1 if key=="prior" else math.exp(-.5*8.75**2))
            near(alpha/(alpha+tail["covered"]*z),scene["tail_estimate"])
            if key!="prior":
                require(0<=scene["nonpositive"]<1,"Nonpositive pressure mass")
            require(len(scene["marginal"])==3 and len(scene["correlations"])==3 and
                    max(map(abs,scene["correlations"]))<=1,"Distribution shape")
            for axis,cut,dist in zip("Tcr",(3825,.1,.45),scene["marginal"]):
                marginal(axes[axis],cut,name+"_"+key,dist)
            for approx in ("steady","coarse"):
                stats = scene[approx]
                require(0<=stats["tv"]<=1 and all(0<=v<=1 for v in stats["events"]),
                        "Approximation comparison")
                if approx=="steady":
                    for m,e in zip(scene["marginal"],stats["events"]):
                        require(abs(m["event"]-e)<=stats["tv"]+1e-12,"TV event bound")
            if key not in ("30","50","70"):
                continue
            panel = next(p for p,n in LEVELS.items() if n==int(key))
            covered = scene["display"]
            require(0<=covered["outside"]<=1,"Outside screen")
            for method in ("local","direct"):
                actual = covered[method]
                screen = pictures[name][method][panel]
                near(math.fsum(v[1] for v in actual["components"]),actual["mass"])
                require(0<=actual["mass"]<=1-covered["outside"]+1e-12 and
                        len(actual["components"])==len(screen["components"]),"Regional coverage")
                for (mass,other),source in zip(actual["components"],screen["components"]):
                    near(mass,source["mass"])
                    require(0<=other<=1,"Transferred mass")


def scrambles(root):
    details = read(root,"sobol")
    seeds = list(range(20071000,20071008))
    require([x["seed"] for x in details["replicates"]]==seeds and len(details["smallest_r"])==8,
            "Scrambling plan")
    for stats,case in zip(details["replicates"],details["smallest_r"]):
        ledger(stats,65536)
        require(0<case["parameters"][2]<2e-5 and case["splits"]>0 and
                case["residual_ml"]<=stats["residual_ml"] and
                case["pair_defect_ml"]<=stats["pair_defect_ml"],"Small resistance case")
        for which in ("radau","bdf"):
            for i in (0,1):
                near(case["predictions"][i],case[which][i],PA_LIMIT)
    entries = table(root,"scrambles")
    row = {(int(x["seed"]),int(x["n"]),x["prior"],x["obs"]):x for x in entries}
    require(len(row)==len(entries)==224,"Repeated or missing Sobol estimates")
    comparison = {prior:{} for prior in SD_R}
    for name,obs in itertools.product(SD_R,OBS):
        result = {}
        for key in ("mean_T","mean_c","mean_r","event_T","event_c","event_r","local","direct"):
            if key in ("local","direct") and obs not in ("30","50","70"):
                continue
            upper = {"mean_T":9825,"mean_c":3.45,"mean_r":3.45}.get(key,1)
            short,long = [[float(row[seed,n,name,obs][key]) for seed in seeds]
                          for n in (32768,65536)]
            require(all(0<=x<=upper for x in short+long),"Sobol statistic out of range")
            result[key] = dict(estimate=mean(long),sd=stdev(long),short=mean(short))
        comparison[name][obs] = result
    return comparison


def native(exe,tests,witnesses):
    args = [exe,"challenge3","text_s1","20"]
    for line in ("","\n","3700 1\n","3700 1 0\n","3700 1 -1\n","3700 1 nan\n",
                 "3700 1 1 extra\n","3700 1 1e-12\n","500 1 1\n"):
        reply = subprocess.run(args,input=line,text=True,capture_output=True)
        require(reply.returncode==1 and reply.stderr and not reply.stdout,"Invalid triple")
    subset = tests[:len(CHECKS):17]+tests[-len(STIFF)::4]
    params = [tuple(float(row[k]) for k in "Tcr") for row in subset+witnesses]
    refs = [tuple(float(row[f"pa{n}_reference"]) for n in (240,480)) for row in subset]
    refs += [(row["pa240"],row["pa480"]) for row in witnesses]
    payload = "".join(" ".join(format(x,".17g") for x in item)+"\n" for item in params)
    out = subprocess.check_output(args,input=payload,text=True)
    result = list(csv.DictReader(io.StringIO(out)))
    require(len(result)==len(params) and ",".join(result[0])==COLUMNS3,"Three-parameter output")
    for row,pair,param in zip(result,refs,params):
        require(tuple(float(row[k]) for k in ("initial_ml","c","r"))==param,"Triple order")
        near(float(row["pa_240"]),pair[0],PA_LIMIT)
        near(float(row["pa_480"]),pair[1],PA_LIMIT)
        require(0<=float(row["max_residual_ml"])<=BALANCE_LIMIT and
                0<=float(row["max_pair_defect_ml"])<=2e-10 and 0<=int(row["max_depth"])<=16
                and 0<=int(row["vascular_splits"])<=int(row["splits"]),"Native ledger")
        if param[2]<.002:
            require(int(row["vascular_splits"])>0,"Missing relaxation subdivision")
    example = result[len(subset)]
    require(bounds.RADIUS<math.hypot(float(example["steady_before"])-25,
                                      float(example["steady_after"])-30)<5.68,"Steady witness")
    plain = [item[:2] for item in params if item[2]==1.]
    payload = "".join(f"{t:.17g} {c:.17g}\n" for t,c in plain)
    reply = subprocess.check_output([exe,"challenge","text_s1","20"],input=payload,text=True)
    baseline = list(csv.DictReader(io.StringIO(reply)))
    require(len(baseline)==len(plain)>0,"Missing pair baseline")
    for row,old in zip((row for row in result if float(row["r"])==1.),baseline):
        require(all(row[key]==v for key,v in old.items()),"Unit resistance mismatch")


def check(root,exe=None):
    tests = controls(root)
    witnesses = families(root)
    screen = read(root,"projection")
    panels(root,screen)
    mass = read(root,"integral")
    integral(root,mass,screen["variants"]["median"]["scores"])
    randomized = scrambles(root)
    if exe:
        native(exe,tests,witnesses)
    print("Zenker three-parameter study | 300 controls, 16 nonunique solutions, steady bound")
    print("Figure 7 | 42929 colored pixels | archive 3/3 local, 1/3 direct | paper 0/3 either")
    print("3 x 122247 projected inputs | 1215000 quadrature cells | 8 x 65536 Sobol samples")
    return screen,mass,witnesses,randomized


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence",type=Path,nargs="?",default=HERE/"evidence")
    parser.add_argument("--exe",type=Path)
    args = parser.parse_args()
    check(args.evidence,args.exe.resolve() if args.exe else None)
