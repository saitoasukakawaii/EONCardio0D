"""Sensitivity to truncating the positive Gaussian prior on the main grid."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from statistics import NormalDist

import numpy as np

from design import GRID, OBS, SD, WIDTH, require
from grid import batch, cells, mesh, quadrature
from posterior import describe, describe_steps, difference, load, log_density, weights
from refine import confirm_splits


def enlarged():
    t,c,dt,dc = quadrature()
    lo,wl = cells(625,825,12)
    hi,wh = cells(8825,10825,120)
    high,wc = cells(3.,4.,45)
    return (np.r_[lo,t,hi],np.r_[c,high],np.r_[wl,dt,wh],np.r_[dc,wc])


def compute(exe,folder,dest,jobs):
    require(1<=jobs<=32,"Choose 1 to 32 workers")
    dest.mkdir(parents=True)
    axes = quadrature()
    t,c = enlarged()[:2]
    use = (t[:,None]>825)&(t[:,None]<8825)&(c<3)
    data = np.zeros((len(t),len(c),WIDTH))
    data[use] = load(folder,GRID,axes[:2]).reshape(-1,WIDTH)
    with ThreadPoolExecutor(max_workers=jobs) as workers:
        pairs = mesh(t,c).reshape(len(t),len(c),2)
        data[~use] = batch(workers,exe,20,pairs[~use])
    np.save(dest/"enlarged.npy",data,allow_pickle=False)


def evaluate(folder,dest):
    base = quadrature()
    extended = enlarged()
    t,c,dt,dc = extended
    main = load(folder,GRID,base[:2])
    data = load(dest,"enlarged",extended[:2])
    use = (t[:,None]>825)&(t[:,None]<8825)&(c<3)
    require(np.array_equal(data[use],main.reshape(-1,WIDTH)),"Reused grid")
    hidden = data[~use].reshape(1,-1,WIDTH)
    norm = NormalDist()
    pv = (norm.cdf(6)-norm.cdf(-4.2))/norm.cdf(4.825)
    pc = (norm.cdf(6)-norm.cdf(-2))/norm.cdf(2)
    alpha = 1-pv*pc
    area = dt[:,None]*dc
    prior = np.sum(np.exp(log_density(data,"normal",10,"prior"))*area)
    result = dict(prior_outside=alpha,steps=describe_steps(hidden),splits=confirm_splits(hidden),
                  observations_sha256=sha256(data.astype("<f8",copy=False).tobytes()).hexdigest(),
                  quadrature=[])
    for sd in SD:
        for obs in OBS:
            p,z = weights(main,"normal",sd,obs,base[2][:,None]*base[3])
            q,new = weights(data,"normal",sd,obs,area)
            before = describe(p,z,*base)
            after = describe(q,new,*extended)
            evidence = float(np.sum(np.exp(new)*area)/prior)
            bound = alpha/(alpha+(1-alpha)*evidence)
            result["quadrature"].append(dict(sd=sd,observation=obs,**after,
                shift=difference(before,after),delta_weak=after["p_weak"]-before["p_weak"],
                delta_low=after["p_low"]-before["p_low"],additional_mass=float(q[~use].sum()),
                scaled_evidence=evidence,remaining_mass_bound=bound))
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("raw",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--jobs",type=int,default=1)
    args = parser.parse_args()
    compute(args.exe.resolve(),args.raw,args.output,args.jobs)
    report = evaluate(args.raw,args.output)
    with (args.output/"tails.json").open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write("\n")
    print("Additional Gaussian nodes",report["steps"])
