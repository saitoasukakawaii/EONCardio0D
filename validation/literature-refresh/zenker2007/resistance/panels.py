"""Project the 95% sets and compare against the Figure 7 scatter panels."""
import argparse
import csv
import json
from pathlib import Path
from statistics import NormalDist

import numpy as np
from scipy.ndimage import label
from scipy.spatial import cKDTree
from trial import (FRACTION, GRIDS, LEVELS, PIXEL_SHA, SD_R, events, prior_log,
                   project, require, support)
from design import TOOLBOX
from posterior import likelihood, normalize
from scan import axes_of, load
from kernel import local


def distances(source,target):
    dist = cKDTree(target).query(source)[0]
    return dict(within5=int(np.sum(dist<=5)),within10=int(np.sum(dist<=10)),
                count=len(dist),p95=float(np.quantile(dist,.95)),maximum=float(dist.max()))


def regions(field,selected,values):
    groups,n = label(selected,structure=np.ones((3,3,3),int))
    components = []
    for i in range(1,n+1):
        index = groups==i
        points = values[index,:3]
        components.append(dict(nodes=len(points),mass=float(field[index].sum()),
                               lower=points.min(0).tolist(),upper=points.max(0).tolist()))
    return sorted(components,key=lambda x:x["mass"],reverse=True)


def compare(key,pixels,field,x):
    ranks = np.sort(field.ravel())
    minimum = ranks[np.searchsorted(np.cumsum(ranks),.05)]
    keep = field>=minimum
    mass = float(field[keep].sum())
    require(mass>=.95-1e-12 and field[field>minimum].sum()<=.95+1e-12,"Invalid density cutoff")
    t,c,r = x[keep,:3].T
    visible = (t>=3000)&(t<=7500)&(c<=2.5)&(r<=2)
    cloud = np.column_stack(project(key,t,c,r))[visible]
    fwd,bwd = distances(pixels,cloud),distances(cloud,pixels)
    passed = all(item["within5"]>=FRACTION*item["count"] for item in (fwd,bwd))
    arg = np.unravel_index(field.argmax(),field.shape)
    checks = dict(nodes=int(keep.sum()),mass=mass,threshold=float(minimum),max=float(field.max()),
                  ties=int((field==minimum).sum()),
                  mode=x[arg][:3].tolist(),invisible=float(field[keep][~visible].sum()),
                  from_image=fwd,to_image=bwd,passed=passed,components=regions(field,keep,x),
                  events=[float(field[mask].sum()) for mask in events(*np.moveaxis(x[...,:3],-1,0))],
                  mean=[float(np.sum(x[...,i]*field)) for i in range(3)],
                  boundary_c=float(field[:,0,:].sum()),boundary_r=float(field[:,:,0].sum()))
    return checks,keep


def ledger(x):
    delta = abs(x[...,3:5]-x[...,5:7]).reshape(-1,2)
    idx = delta.argmax(axis=0)
    return dict(points=len(delta),residual_ml=float(x[...,-1].max()),
                pair_defect_ml=float(x[...,10].max()),
                step_splits=int(np.sum(x[...,7]>0)),relaxation=int(np.sum(x[...,9]>0)),
                other=int(np.sum(x[...,7]>x[...,9])),depth=int(x[...,8].max()),
                pressure_difference=delta.max(axis=0).tolist(),
                worst_parameters=x.reshape(len(delta),-1)[idx,:3].tolist())


def study(folder,output,variant):
    axes = axes_of(variant)
    x = load(folder,variant,axes)
    pixels = support()
    norm = NormalDist(4825,1000)
    entry = dict(ledger=ledger(x),below_625=(norm.cdf(625)-norm.cdf(0))/(1-norm.cdf(0)),
                 ranges=[[float(a[0]),float(a[-1])] for a in axes],scores={})
    for name,sd in SD_R.items():
        density = prior_log(*np.moveaxis(x[...,:3],-1,0),sd)
        w = normalize(np.exp(density+likelihood(x[...,3],25,5)))
        filtered,stats = local(axes,w)
        entry["scores"][name] = dict(kernel=stats)
        for mode,base in (("local",filtered),("direct",w)):
            scores = {}
            rows = []
            for key,obs in LEVELS.items():
                field = normalize(base*np.exp(likelihood(x[...,4],obs,5)))
                score,keep = compare(key,pixels[key],field,x)
                scores[key] = score
                if variant=="median":
                    for (i,j,k),mass in zip(np.argwhere(keep),field[keep]):
                        rows.append([key,i+4,j,k,format(mass,".17g")])
            if rows:
                with (output/f"{name}-{mode}.csv").open("x",encoding="ascii",newline="") as f:
                    writer = csv.writer(f,lineterminator="\n")
                    writer.writerow(["panel","i","j","k","probability"])
                    writer.writerows(rows)
            entry["scores"][name][mode] = scores
            print(variant,name,mode,sum(s["passed"] for s in scores.values()),
                  "nodes",[s["nodes"] for s in scores.values()],flush=True)
    return entry


def save(folder,output):
    report = dict(pixels=PIXEL_SHA,toolbox=TOOLBOX,variants={})
    for variant in GRIDS:
        report["variants"][variant] = study(folder,output,variant)
    with (output/"projection.json").open("x",encoding="utf8") as f:
        json.dump(report,f,allow_nan=False,indent=2)
        f.write("\n")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    save(args.folder,args.output)
