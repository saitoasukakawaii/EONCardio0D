"""Deterministic, volume-weighted quadrature, without posterior smoothing."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
from scipy.ndimage import label

from trial import BINS, LEVELS, OBS, SD_R, prior_log, require
from panels import ledger
from posterior import likelihood, normalize, tv
from scan import axes_of, load, quadrature


def basis(axes,widths,sd):
    t,c,r = axes
    density = prior_log(t[:,None,None],c[None,:,None],r[None,None,:],sd)
    volume = widths[0][:,None,None]*widths[1][None,:,None]*widths[2][None,None,:]
    return normalize(volume*np.exp(density))


def update(data,prior,obs,steady=False):
    if obs=="prior":
        return prior,1.,0.
    i = 5 if steady else 3
    before = prior*np.exp(likelihood(data[...,i],25,5))
    if obs=="before":
        return normalize(before),float(before.sum()),0.
    after = np.exp(likelihood(data[...,i+1],float(obs),5))
    joint = before*after
    result = normalize(joint)
    delta = tv(result,normalize(normalize(before)*after))
    require(delta<=1e-12,"Order dependence in direct update")
    return result,float(joint.sum()),delta


def tails(sd):
    laws = [NormalDist(4825,1000),NormalDist(1,.5),NormalDist(1,sd)]
    low = (laws[0].cdf(625)-laws[0].cdf(0))/(1-laws[0].cdf(0))
    inside = math.prod((law.cdf(axis[-1][1])-law.cdf(axis[0][0]))/(1-law.cdf(0))
                       for law,axis in zip(laws,BINS))
    return dict(low=low,high=1-inside-low,covered=inside)


def marginal(axis,width,mass,cut):
    cdf = np.cumsum(mass)
    interval = []
    for q in (.05,.95):
        i = np.searchsorted(cdf,q)
        interval.append(float(axis[i]+(.5-(cdf[i]-q)/mass[i])*width[i]))
    event = float(mass@np.clip(.5+(cut-axis)/width,0,1))
    return dict(mean=float(axis@mass),interval=interval,event=event)


def measures(axes,widths,field):
    marginals = [field.sum(axis=tuple(j for j in range(3) if j!=i)) for i in range(3)]
    stats = [marginal(*args) for args in zip(axes,widths,marginals,(3825,.1,.45))]
    centered = []
    for axis,dist,item in zip(axes,marginals,stats):
        v = axis-item["mean"]
        centered.append(v/np.sqrt((v*v)@dist))
    corr = [float(centered[i]@field.sum(axis=3-i-j)@centered[j]) for i,j in ((0,1),(0,2),(1,2))]
    return dict(marginal=stats,correlations=corr),marginals


def coarsen(field):
    return field.reshape(*(i for n in field.shape for i in (n//3,3))).sum(axis=(1,3,5))


def overlap(axes,widths):
    matrices = []
    for screen,grid,width in zip(axes_of("median"),axes,widths):
        step = np.diff(screen).mean()
        lo = np.maximum(screen[:,None]-.5*step,grid-.5*width)
        hi = np.minimum(screen[:,None]+.5*step,grid+.5*width)
        matrix = np.maximum(hi-lo,0.)/width
        require(np.all(matrix.sum(axis=0)<=1+1e-11),"Overlapping display cells")
        matrices.append(matrix)
    return matrices


def display_mass(folder,prior,panel,field,matrices):
    mapped = np.einsum("ai,bj,ck,ijk->abc",*matrices,field,optimize=True)
    outside = 1-float(mapped.sum())
    require(-1e-12<=outside<=1,"Mass transfer")
    coverage = dict(outside=max(0.,outside))
    for method in ("local","direct"):
        selected = np.zeros_like(mapped)
        with (folder/f"{prior}-{method}.csv").open(encoding="ascii") as f:
            for row in csv.DictReader(f):
                if row["panel"]==panel:
                    i,j,k = (int(row[name]) for name in "ijk")
                    selected[i-4,j,k] = float(row["probability"])
        require(.95<=selected.sum()<=1,"Missing projected points")
        groups,n = label(selected>0,structure=np.ones((3,3,3),int))
        groups = [(float(selected[groups==i].sum()),float(mapped[groups==i].sum()))
                  for i in range(1,n+1)]
        coverage[method] = dict(mass=float(mapped[selected>0].sum()),
                                components=sorted(groups,reverse=True))
    return coverage


def analyze(data,axes,widths,coarse,small,folder):
    step = tuple(slice(1,None,3) for _ in axes)
    sampled = data[step]
    for i,a in enumerate(coarse):
        require(np.allclose(coarse[i],axes[i][1::3],rtol=0,atol=1e-10),"Shared midpoints")
    matrices = overlap(axes,widths)
    panels = {str(v):k for k,v in LEVELS.items()}
    report = dict(ledger=ledger(data),prior={})
    curves = {}
    for name,sd in SD_R.items():
        prior = basis(axes,widths,sd)
        reduced = basis(coarse,small,sd)
        omitted = tails(sd)
        outcomes = {}
        for obs in OBS:
            field,z,order = update(data,prior,obs)
            long,_,_ = update(data,prior,obs,steady=True)
            short,_,_ = update(sampled,reduced,obs)
            result,marginals = measures(axes,widths,field)
            curves[name+"_"+obs] = np.concatenate(marginals)
            alpha = omitted["high"]+omitted["low"]*(1. if obs=="prior" else math.exp(-.5*8.75**2))
            result.update(dict(likelihood=z,order_tv=order,tail_estimate=alpha/(alpha+omitted["covered"]*z)))
            for key,value,coords,cell,base in (("steady",long,axes,widths,field),
                                                ("coarse",short,coarse,small,coarsen(field))):
                alt,_ = measures(coords,cell,value)
                result[key] = dict(tv=tv(base,value),
                                   mean=[v["mean"] for v in alt["marginal"]],
                                   events=[v["event"] for v in alt["marginal"]])
            if obs!="prior":
                nonpositive = data[...,3]<=0
                if obs!="before":
                    nonpositive |= data[...,4]<=0
                result["nonpositive"] = float(field[nonpositive].sum())
            if obs in panels:
                result["display"] = display_mass(folder,name,panels[obs],field,matrices)
            outcomes[obs] = result
            print(name,obs,"event probabilities",np.round([i["event"] for i in result["marginal"]],5),
                  "TV",round(result["coarse"]["tv"],5),flush=True)
        report["prior"][name] = dict(omitted=omitted,outcomes=outcomes)
    return report,curves


def save(folder,output):
    data = load(folder,"integral")
    axes,widths = quadrature()
    report,curves = analyze(data,axes,widths,*quadrature(3),output)
    with (output/"integral.json").open("x",encoding="utf8") as f:
        json.dump(report,f,allow_nan=False,indent=2)
        f.write("\n")
    with (output/"marginals.csv").open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["axis","center","width",*curves.keys()])
        for j,axis in enumerate("Tcr"):
            offset = sum(map(len,axes[:j]))
            for i,(mid,width) in enumerate(zip(axes[j],widths[j])):
                writer.writerow([axis,mid,width,*(v[offset+i] for v in curves.values())])


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    save(args.folder,args.output)
