"""Deterministic quadrature and independent display-grid screening, Zenker Figures 5 and 6."""
import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
from scipy.special import logsumexp

from design import (BALANCE_LIMIT, COLOR_LIMIT, COLOR_SHA, GRID, OBS, ORDER_LIMIT,
                    PANELS, PA_LIMIT, PRIOR, SD, SHOWN, SOURCES, TV_LIMIT, VARIANTS, WIDTH,
                    crosscheck, ranges, require)
from grid import image_grid, quadrature
from independent import compare


def load(folder,name,axes):
    t,c = axes
    x = np.load(folder/(name+".npy"),allow_pickle=False)
    require(x.shape==(len(t),len(c),WIDTH) and np.isfinite(x).all() and
            np.all(x[:,:,0]==t[:,None]) and np.all(x[:,:,1]==c[None,:]) and
            0<=x[:,:,-1].min()<=x[:,:,-1].max()<=BALANCE_LIMIT,"Invalid grid "+name)
    return x


def prior(t,c,kind):
    if kind=="normal":
        return -.5*(((t-4825)/1000)**2+((c-1)/.5)**2)
    require(kind=="uniform","Unknown prior")
    return np.where((t>=2825)&(t<=6825)&(c>0)&(c<=2),0.,-np.inf)


def likelihood(prediction,observation,sd):
    return -.5*((prediction-observation)/sd)**2


def log_density(data,kind,sd,observation,steady=False):
    p = prior(data[:,:,0],data[:,:,1],kind)
    offset = 4 if steady else 2
    if observation!="prior":
        p = p+likelihood(data[:,:,offset],25,sd)
    if observation not in ("prior","before"):
        p = p+likelihood(data[:,:,offset+1],float(observation),sd)
    return p


def tv(a,b):
    return float(abs(a-b).sum()*.5)


def normalize(weights):
    total = weights.sum()
    require(np.isfinite(total) and total>0,"Empty distribution")
    return weights/total


def color_levels(density):
    # A flat MATLAB surface colors each face from its first vertex.
    z = np.exp(density-np.max(density))
    if np.ptp(z)==0:
        return np.full((50,50),32,dtype=int)
    relative = (z-z.min())/np.ptp(z)
    return np.minimum(63,np.floor(relative[:50,:50]*64)).astype(int)


def color_metrics(target,computed):
    delta = abs(target-computed)
    mae = float(delta.mean()/63)
    distance = tv(normalize(target),normalize(computed))
    return dict(mae=mae,tv=distance,passed=mae<=COLOR_LIMIT and distance<=TV_LIMIT)


def panels(folder,computed=None):
    colors = crosscheck()
    result = {}
    for code in SOURCES:
        for variant in VARIANTS:
            table = load(folder,code+"-"+variant,image_grid(code,variant))
            for label in PANELS:
                if not label.startswith(code):
                    continue
                family = "normal" if label[0]=="5" else "uniform"
                sd = 10 if label[1]=="A" else 30
                key = SHOWN[int(label[2])-1]
                estimate = color_levels(log_density(table,family,sd,key))
                if variant=="median" and computed is not None:
                    computed[label] = estimate
                metrics = color_metrics(np.array(colors[label]),estimate)
                result.setdefault(label,{})[variant] = metrics
    return result


def weights(data,kind,sd,observation,area,steady=False):
    density = log_density(data,kind,sd,observation,steady)
    logp = density+np.log(area)
    mass = np.exp(logp-logsumexp(logp))
    require(abs(mass.sum()-1)<1e-12,"Mass normalization")
    return mass,density


def check_order(data,kind,sd,obs,area,joint):
    # Normal-space sequential update, independently of the log-sum-exp path.
    p = normalize(np.exp(prior(data[:,:,0],data[:,:,1],kind))*area)
    if obs!="prior":
        p = normalize(p*np.exp(likelihood(data[:,:,2],25,sd)))
    if obs not in ("prior","before"):
        p = normalize(p*np.exp(likelihood(data[:,:,3],float(obs),sd)))
    discrepancy = tv(p,joint)
    require(discrepancy<=ORDER_LIMIT,"Inconsistent sequential update")
    return discrepancy


def estimate(values,widths,probability):
    mean = np.dot(values,probability)
    cumulative = np.r_[0.,np.cumsum(probability)]
    edges = np.r_[values-widths/2,values[-1]+widths[-1]/2]
    interval = np.interp([.05,.95],cumulative,edges)
    return float(mean),interval.tolist()


def describe(mass,density,t,c,dt,dc):
    mt,it = estimate(t,dt,mass.sum(axis=1))
    mc,ic = estimate(c,dc,mass.sum(axis=0))
    x,y = t[:,None]-mt,c[None,:]-mc
    rho = np.sum(mass*x*y)/math.sqrt(np.sum(mass*x*x)*np.sum(mass*y*y))
    i,j = np.unravel_index(np.argmax(density),density.shape)
    return dict(mean=[mt,mc],interval90=[it,ic],correlation=float(rho),
                map=None if np.ptp(density[np.isfinite(density)])==0 else [float(t[i]),float(c[j])],
                p_weak=float(mass[:,c<.1].sum()),p_low=float(mass[t<3825,:].sum()))


def compare_grid(fine,coarse):
    return tv(fine.reshape(coarse.shape[0],3,coarse.shape[1],3).sum(axis=(1,3)),coarse)


def difference(a,b):
    return [float(y-x) for x,y in zip(a["mean"],b["mean"])]


def analysis(data):
    t,c,dt,dc = quadrature()
    area = dt[:,None]*dc
    coarse_axes = quadrature(3)
    tc,cc,wt,wc = coarse_axes
    coarse = data[1::3,1::3,:]
    require(np.allclose(coarse[:,:,0],tc[:,None],rtol=0,atol=1e-10) and
            np.allclose(coarse[:,:,1],cc[None,:],rtol=0,atol=1e-13),"Non-nested midpoints")
    report = []
    for kind in PRIOR:
        for sd in SD:
            for observation in OBS:
                p,z = weights(data,kind,sd,observation,area)
                order = check_order(data,kind,sd,observation,area,p)
                small,sz = weights(coarse,kind,sd,observation,wt[:,None]*wc)
                sta,ss = weights(data,kind,sd,observation,area,True)
                summary = describe(p,z,t,c,dt,dc)
                alternate = describe(sta,ss,t,c,dt,dc)
                prior_grid = describe(small,sz,*coarse_axes)
                report.append(dict(prior=kind,sd=sd,observation=observation,order_tv=order,
                                   **summary,steady_tv=tv(p,sta),grid_tv=compare_grid(p,small),
                                   steady_shift=difference(summary,alternate),
                                   grid_shift=difference(summary,prior_grid)))
    return report


def tail_mass():
    probability = 1.
    for mean,sd,left,right in ((4825.,1000.,825.,8825.),(1.,.5,0.,3.)):
        distribution = NormalDist(mean,sd)
        probability *= (distribution.cdf(right)-distribution.cdf(left))/(1-distribution.cdf(0))
    return 1-probability


def endpoints(data):
    events = []
    for k in (2,3):
        diff = abs(data[:,:,k]-data[:,:,k+2])
        i,j = np.unravel_index(diff.argmax(),diff.shape)
        events.append(dict(maximum=float(diff[i,j]),p99=float(np.quantile(diff,.99)),
                           above_limit=int((diff>PA_LIMIT).sum()),pair=data[i,j,:2].tolist(),
                           finite=float(data[i,j,k]),steady=float(data[i,j,k+2])))
    return events


def describe_steps(data):
    splits = data[:,:,6]
    depths = data[:,:,7]
    require(np.all(splits>=depths) and np.all((depths>=0)&(depths<=16)) and
            np.all(splits==splits.astype(int)) and np.all(depths==depths.astype(int)),"Subdivision")
    require(np.array_equal(splits>0,depths>0),"Inconsistent subdivision")
    return dict(samples=int(splits.size),trajectories=int(np.count_nonzero(splits)),
                total=int(splits.sum()),depth=int(depths.max()),ledger=float(data[:,:,-1].max()))


def output(folder,dest):
    data = load(folder,GRID,quadrature()[:2])
    primary = {}
    result = dict(colors=COLOR_SHA,limits=dict(color=COLOR_LIMIT,tv=TV_LIMIT,pressure=PA_LIMIT,
                  ledger=BALANCE_LIMIT,order=ORDER_LIMIT),prior_tail=tail_mass(),steps=describe_steps(data),
                  endpoints=endpoints(data),reference=compare(folder),panels=panels(folder,primary),
                  quadrature=analysis(data))
    dest.mkdir(parents=True)
    with (dest/"computed.csv").open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["panel","row",*(f"col{j}" for j in range(50))])
        for key in PANELS:
            for i,row in enumerate(primary[key]):
                writer.writerow([key,i,*row])
    result["computed_sha256"] = sha256((dest/"computed.csv").read_bytes()).hexdigest()
    result["observations_sha256"] = sha256(data.astype("<f8",copy=False).tobytes()).hexdigest()
    result["display_ranges"] = {k:{v:list(ranges(k,v)) for v in VARIANTS} for k in SOURCES}
    with (dest/"results.json").open("x",encoding="utf8") as f:
        json.dump(result,f,allow_nan=False,indent=2)
        f.write("\n")
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw",type=Path)
    parser.add_argument("destination",type=Path)
    args = parser.parse_args()
    results = output(args.raw,args.destination)
    print("Forward checks",results["steps"])
    print("Screened panels",sum(x["median"]["passed"] for x in results["panels"].values()))
