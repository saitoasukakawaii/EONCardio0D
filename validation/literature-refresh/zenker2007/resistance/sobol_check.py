"""Independent scrambled Sobol trials on the same parameter rectangle."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import time

import numpy as np
import scipy
from scipy.stats import qmc

from trial import (BALANCE_LIMIT, LEVELS, OBS, PA_LIMIT, SD_R, WIDTH, events,
                   picture, prior_log, require)
from audit_resistance import points
from grid import batch
from independent import reference
from panels import ledger
from posterior import likelihood, normalize

SEEDS = range(20071000,20071008)
N = 2**16
TRANSFORM = (((0,.05,.50,.90,1.),(625,3375,3925,6025,9825)),
             ((0,.20,.50,.90,1.),(0,.02,.2,1.8,3.45)),
             ((0,.22,.40,.90,1.),(0,.2,.55,1.55,3.45)))


def sample(seed):
    unit = qmc.Sobol(d=3,scramble=True,bits=32,seed=seed).random_base2(16)
    coords = np.empty_like(unit)
    jac = np.ones(N)
    for j,(levels,knots) in enumerate(TRANSFORM):
        u = unit[:,j]
        coords[:,j] = np.interp(u,levels,knots)
        idx = np.searchsorted(levels,u,side="right")-1
        jac *= (np.diff(knots)/np.diff(levels))[idx]
    require(np.min(coords)>0 and np.min(jac)>0,"Invalid sample")
    return coords,jac


def compute(exe,folder,jobs):
    require(1<=jobs<=32,"Choose 1 to 32 workers")
    folder.mkdir(parents=True)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for seed in SEEDS:
            coords,_ = sample(seed)
            # Put expensive low-resistance trajectories first, with one
            # early member per group. Undo the scheduling permutation.
            index = np.argsort(coords[:,2],kind="stable").reshape(-1,N//512).T.ravel()
            start = time.perf_counter()
            values = batch(pool,exe,20,coords[index])[np.argsort(index)]
            require(np.array_equal(values[:,:3],coords),"Sobol ordering")
            np.save(folder/f"{seed}.npy",values,allow_pickle=False)
            print(seed,"ledger",float(values[:,-1].max()),"time",round(time.perf_counter()-start,2),
                  flush=True)


def assignment(params):
    axes = picture(.5)
    indices = []
    valid = np.ones(len(params),dtype=bool)
    for dim,axis in enumerate(axes):
        j = np.floor(.5+(params[:,dim]-axis[0])/(axis[1]-axis[0])).astype(int)
        valid &= (j>=0)&(j<len(axis))
        indices.append(np.clip(j,0,len(axis)-1))
    return tuple(indices),valid


def selection(output):
    sets = {}
    for prior in SD_R:
        for mode in ("local","direct"):
            for panel,group in points(output,prior,mode).items():
                mask = np.zeros((47,51,51),dtype=bool)
                for i,j,k in group:
                    mask[i-4,j,k] = True
                sets[prior,mode,str(LEVELS[panel])] = mask
    return sets


def stats(seed,data,jac,sets):
    index,inside = assignment(data[:,:3])
    on_screen = {key:mask[index]&inside for key,mask in sets.items()}
    flags = np.column_stack(events(*data[:,:3].T))
    for name,sd in SD_R.items():
        base = jac*np.exp(prior_log(*data[:,:3].T,sd))
        initial = base*np.exp(likelihood(data[:,3],25,5))
        for obs in OBS:
            prob = base if obs=="prior" else initial
            if obs not in ("prior","before"):
                prob = prob*np.exp(likelihood(data[:,4],float(obs),5))
            for n in (N//2,N):
                w = normalize(prob[:n])
                regions = [float(w[on_screen[name,mode,obs][:n]].sum()) if (name,mode,obs) in sets
                           else "" for mode in ("local","direct")]
                yield [seed,n,name,obs,*np.sum(data[:n,:3]*w[:,None],axis=0),
                       *np.sum(flags[:n]*w[:,None],axis=0),*regions]


def save(folder,output):
    sets = selection(output)
    summary = dict(numpy=np.__version__,scipy=scipy.__version__,replicates=[])
    allrows = []
    worst = []
    for seed in SEEDS:
        params,jac = sample(seed)
        data = np.load(folder/f"{seed}.npy",allow_pickle=False)
        require(data.shape==(N,WIDTH) and np.isfinite(data).all() and
                np.array_equal(data[:,:3],params),"Sample identity")
        require(np.all((0<=data[:,-1])&(data[:,-1]<=BALANCE_LIMIT)),"Volume drift")
        record = ledger(data)
        record.update(seed=seed)
        summary["replicates"].append(record)
        worst.append(data[data[:,2].argmin()])
        allrows.extend(stats(seed,data,jac,sets))
    cases = np.array(worst)
    refs = [reference(cases[:,:3],method=method,max_step=1.) for method in ("Radau","BDF")]
    errors = [float(abs(ref-cases[:,3:5]).max()) for ref in refs]
    require(max(errors)<PA_LIMIT,"Low-resistance integrator check")
    summary["smallest_r"] = [dict(parameters=row[:3].tolist(),predictions=row[3:5].tolist(),
                                  radau=r.tolist(),bdf=b.tolist(),splits=int(row[9]),
                                  residual_ml=float(row[-1]),pair_defect_ml=float(row[10]))
                             for row,r,b in zip(cases,*refs)]
    with (output/"scrambles.csv").open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["seed","n","prior","obs","mean_T","mean_c","mean_r",
                         "event_T","event_c","event_r","local","direct"])
        writer.writerows(allrows)
    with (output/"sobol.json").open("x",encoding="utf8") as f:
        json.dump(summary,f,allow_nan=False,indent=2)
        f.write("\n")
    print("Low-resistance error",errors)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    p.add_argument("--evidence",type=Path)
    args = p.parse_args()
    compute(args.exe.resolve(),args.folder,args.jobs)
    if args.evidence:
        save(args.folder,args.evidence)
