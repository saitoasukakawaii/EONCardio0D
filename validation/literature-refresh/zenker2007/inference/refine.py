"""Additional resolution and domain checks after the initial two-observation study."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np

from design import GRID, OBS, PA_LIMIT, PRIOR, SD, WIDTH, crosscheck, require
from grid import batch, image_grid, mesh, quadrature
from independent import reference
from posterior import (color_levels, color_metrics, describe, describe_steps, difference, load,
                       log_density, normalize, tv, weights)


def refine(x,widths,n):
    ids = np.repeat(np.arange(len(x)),n)
    starts = np.cumsum(n)-n
    k = np.arange(len(ids))-starts[ids]
    move = k-n[ids]//2
    w = widths[ids]/n[ids]
    return x[ids]+w*move,w,ids,move==0,starts


def layout():
    t,c,dt,dc = quadrature()
    finer_t = ((1825<t)&(t<2325))|((3325<t)&(t<3825))
    new_t,dv,iv,old_v,start_t = refine(t,dt,np.where(finer_t,5,1))
    new_c,dw,ic,old_c,start_c = refine(c,dc,np.where(c<.0125,9,1))
    original = old_v[:,None]&old_c[None,:]
    return (new_t,new_c,dv,dw),original,(start_t,start_c)


def compute(exe,folder,output,jobs):
    require(1<=jobs<=32,"Choose 1 to 32 workers")
    output.mkdir(parents=True)
    t,c = quadrature()[:2]
    main = load(folder,GRID,(t,c))
    (nt,nc,_,_),original,_ = layout()
    pairs = mesh(nt,nc).reshape(len(nt),len(nc),2)
    require(np.array_equal(pairs[original],main[:,:,:2].reshape(-1,2)),"Incompatible center ordering")
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for code in ("5A","6"):
            axes = image_grid(code,"median")
            data = batch(pool,exe,40,mesh(*axes)).reshape(51,51,WIDTH)
            np.save(output/f"{code}-40.npy",data,allow_pickle=False)
            print(code,"40/s",describe_steps(data),flush=True)
        start = time.perf_counter()
        study = np.zeros((len(nt),len(nc),WIDTH))
        study[original] = main.reshape(-1,WIDTH)
        study[~original] = batch(pool,exe,20,pairs[~original])
        np.save(output/"expanded.npy",study,allow_pickle=False)
        print("Refined",describe_steps(study),round(time.perf_counter()-start,2),"seconds",flush=True)

def signal_mass(data,probability,observation):
    if observation=="prior":
        return None
    active = data[:,:,2]>0
    if observation!="before":
        active = active & (data[:,:,3]>0)
    conditioned = normalize(probability*active)
    return dict(nonpositive=float(probability[~active].sum()),
                mean=[float(np.sum(conditioned*data[:,:,j])) for j in (0,1)])


def confirm_splits(data):
    subset = data[data[:,:,6]>0]
    if not len(subset):
        return []
    other = reference(subset[:,:2])
    require(np.max(abs(subset[:,2:4]-other))<=PA_LIMIT,"Subdivision changed an observation")
    return [dict(parameters=x[:2].tolist(),native=x[2:4].tolist(),dop853=y.tolist(),
                 splits=int(x[6]),depth=int(x[7])) for x,y in zip(subset,other)]


def panel_recheck(folder,new):
    colors = crosscheck()
    ret = {}
    for label,sd in (("5A3",10),("6B3",30)):
        code = "5A" if label[0]=="5" else "6"
        axes = image_grid(code,"median")
        coarse = load(folder,code+"-median",axes)
        fine = load(new,code+"-40",axes)
        kind = "normal" if code=="5A" else "uniform"
        a,b = [color_levels(log_density(x,kind,sd,"30")) for x in (coarse,fine)]
        delta = abs(coarse[:,:,2:4]-fine[:,:,2:4])
        ret[label] = dict(**color_metrics(np.array(colors[label]),b),
                          changed=int(np.count_nonzero(a!=b)),max_pressure=float(delta.max()))
    return ret


def verify(folder,new):
    axes = quadrature()
    t,c,dt,dc = axes
    expanded,original,(a,b) = layout()
    nt,nc,dv,dw = expanded
    main = load(folder,GRID,(t,c))
    study = load(new,"expanded",(nt,nc))
    require(np.array_equal(study[original],main.reshape(-1,WIDTH)),"Reused samples changed")
    result = dict(steps=describe_steps(study),new_samples=int((~original).sum()),
                  splits=confirm_splits(study),panels=panel_recheck(folder,new),
                  observations_sha256=sha256(study.astype("<f8",copy=False).tobytes()).hexdigest(),
                  quadrature=[])
    for kind in PRIOR:
        for sd in SD:
            for obs in OBS:
                p,density = weights(main,kind,sd,obs,dt[:,None]*dc)
                q,alt = weights(study,kind,sd,obs,dv[:,None]*dw)
                compressed = np.add.reduceat(np.add.reduceat(q,a,axis=0),b,axis=1)
                require(abs(compressed.sum()-1)<1e-12,"Refined mass mismatch")
                ordinary = describe(p,density,*axes)
                refined = describe(q,alt,*expanded)
                result["quadrature"].append(dict(prior=kind,sd=sd,observation=obs,
                    **refined,tv=tv(p,compressed),shift=difference(ordinary,refined),
                    first_cell=float(p[:,0].sum()),first_band=float(q[:,nc<.00125].sum()),
                    narrowest=float(q[:,0].sum()),positive=signal_mass(study,q,obs)))
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("raw",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--jobs",type=int,default=1)
    args = parser.parse_args()
    compute(args.exe.resolve(),args.raw,args.output,args.jobs)
    report = verify(args.raw,args.output)
    with (args.output/"refinement.json").open("x",encoding="utf8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write("\n")
    print("Refinement",report["steps"])
