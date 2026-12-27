"""Ihler-style local bandwidth study on the reported square display grids.

All Gaussian sums are evaluated directly, exploiting a special property of
these grids. No toolbox binaries, estimated digitized values or source code
are used in bandwidth selection.
"""
import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree

from design import PANELS, SHOWN, TOOLBOX, VARIANTS, crosscheck, require
from grid import image_grid
from posterior import color_levels, color_metrics, likelihood, load, log_density, normalize

def kernels(t,c,bw):
    return tuple(np.exp(-.5*((x[:,None]-x)/bw)**2) for x in (t,c))


def leave_out(t,c,w,bw):
    # Remove the diagonal term before summation. This avoids subtracting a
    # large self-contribution from a rounded density at low-mass points.
    a,b = kernels(t,c,bw)
    np.fill_diagonal(a,0.)
    other_rows = (a@w)@b.T
    np.fill_diagonal(b,0.)
    same_row = w@b.T
    return (other_rows+same_row)/((1-w)*(2*math.pi*bw*bw))


def verify(t,c,w,bw,estimate):
    x,y = np.meshgrid(t,c,indexing="ij")
    points = np.column_stack((x.ravel(),y.ravel()))
    count = math.isqrt(w.size)
    require(count**2==w.size and w.shape==(count,count),"Expected square grid")
    radius,_ = cKDTree(points).query(points,k=[count+1])
    delta = float(np.max(abs(radius/(t[1]-t[0])-1)))
    require(delta<1e-10,"Relative bandwidth not constant")
    exact = leave_out(t,c,w,bw)
    errors = []
    for i in (0,count-1,w.size-1,w.size-count,w.size//2,int(w.argmax())):
        sq = np.sum(((points-points[i])/bw)**2,axis=1)
        terms = np.exp(-.5*sq)/(2*math.pi*bw*bw)*w.ravel()
        weighted = math.fsum(terms)
        terms[i] = 0
        excluded = math.fsum(terms)/(1-w.flat[i])
        errors.extend([abs(weighted/estimate.flat[i]-1),abs(excluded/exact.flat[i]-1)])
    require(max(errors)<1e-10,"Leave-one-out verification failed")
    return dict(neighbor_relative=delta,direct_relative=float(max(errors)))


def filter_weights(table,kind,sd):
    t,c = table[:,0,0],table[0,:,1]
    raw = log_density(table,kind,sd,"before")
    w = normalize(np.exp(raw-raw.max()))
    lower = float(min(np.min(np.diff(t)),np.min(np.diff(c))))
    upper = math.hypot(np.ptp(t),np.ptp(c))

    def loss(log_bw):
        excluded = leave_out(t,c,w,math.exp(log_bw))
        require(np.isfinite(excluded).all() and np.all(excluded>0),"Zero conditional density")
        return float(-np.sum(w*np.log(excluded)))

    lo,hi = math.log(lower),math.log(upper)
    opt = minimize_scalar(loss,method="bounded",bounds=(lo,hi),options={"xatol":1e-9})
    require(opt.success,opt.message)
    log_bw = min((lo,opt.x,hi),key=loss)
    bw = math.exp(log_bw)
    result = []
    for scale in (1.,1.01):
        a,b = kernels(t,c,bw*scale)
        value = ((a@w)@b.T)/(2*math.pi*(bw*scale)**2)
        result.append(value)
    check = verify(t,c,w,bw,result[0])
    check.update(dict(bandwidth=bw,minimum=lower,loss=loss(log_bw),
                      upper_boundary_loss=loss(hi),weights=int(w.size)))
    return tuple(map(np.log,result)),check


def study(folder):
    targets = crosscheck()
    report = dict(toolbox_sha256=TOOLBOX,scenarios={})
    grids = {}
    for branch in ("5A","5B","6A","6B"):
        code = branch if branch[0]=="5" else "6"
        family = "normal" if code!="6" else "uniform"
        sd = 10 if branch[1]=="A" else 30
        for variant in VARIANTS:
            x = load(folder,code+"-"+variant,image_grid(code,variant))
            smoothed,stats = filter_weights(x,family,sd)
            stats["panels"] = {}
            for row,obs in enumerate(SHOWN,1):
                label = branch+str(row)
                target = np.array(targets[label])
                if row<3:
                    surface = log_density(x,family,sd,obs)
                    surfaces = [surface,surface]
                else:
                    l = likelihood(x[:,:,3],float(obs),sd)
                    surfaces = [density+l for density in smoothed]
                main,wide = map(color_levels,surfaces)
                stats["panels"][label] = dict(local=color_metrics(target,main),
                                               plus_one_percent=color_metrics(target,wide))
                if variant=="median":
                    grids[label] = main
            report["scenarios"][branch+"-"+variant] = stats
    return report,grids


def save(folder,output):
    report,grids = study(folder)
    with (output/"smoothed.csv").open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["panel","row",*(f"col{j}" for j in range(50))])
        for key in PANELS:
            for i,row in enumerate(grids[key]):
                writer.writerow([key,i,*row])
    report["computed_sha256"] = sha256((output/"smoothed.csv").read_bytes()).hexdigest()
    with (output/"smoothing.json").open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write("\n")
    for label,stats in report["scenarios"].items():
        if not label.endswith("-median"):
            continue
        print(label,stats["bandwidth"],"passed",
              sum(x["local"]["passed"] for x in stats["panels"].values()))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw",type=Path)
    parser.add_argument("evidence",type=Path)
    args = parser.parse_args()
    save(args.raw,args.evidence)
