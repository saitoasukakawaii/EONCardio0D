"""Run the challenge at each quadrature cell or Figure 7 vertex."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

import numpy as np
from trial import (BALANCE_LIMIT, BINS, CHECKS, GRIDS, STIFF, WIDTH, picture,
                   require, support)
from grid import batch, cells, evaluate


def quadrature(stride=1):
    axes,widths = [],[]
    for bins in BINS:
        pieces = [cells(a,b,n//stride) for a,b,n in bins]
        level,width = (np.concatenate(rows) for rows in zip(*pieces))
        axes.append(level)
        widths.append(width)
    return axes,widths


def axes_of(name):
    if name=="integral":
        return quadrature()[0]
    return list(map(np.asarray,picture(GRIDS[name])))


def mesh(axes):
    return np.stack(np.meshgrid(*axes,indexing="ij"),axis=-1).reshape(-1,3)


def load(folder,name,axes=None):
    if axes is None:
        axes = axes_of(name)
    data = np.load(folder/(name+".npy"),mmap_mode="r",allow_pickle=False)
    shape = tuple(map(len,axes))
    require(data.shape==(*shape,WIDTH) and np.isfinite(data).all(),name+" incomplete")
    for j,axis in enumerate(axes):
        target = np.broadcast_to(np.reshape(axis,[-1 if i==j else 1 for i in range(3)]),shape)
        require(np.array_equal(data[...,j],target),name+" coordinate mismatch")
    require(np.all((0<=data[...,-1])&(data[...,-1]<=BALANCE_LIMIT)) and
            np.all((0<=data[...,10])&(data[...,10]<=2e-10)),name+" ledger")
    require(np.all((data[...,7:10]>=0)&(data[...,7:10]%1==0)) and
            np.all((data[...,9]<=data[...,7])&(data[...,8]<=16)),name+" split counts")
    return data


def execute(pool,exe,folder,name,axes,steps=20):
    shape = tuple(map(len,axes))
    path = folder/(name+".npy")
    require(not path.exists(),str(path)+" already exists")
    data = np.lib.format.open_memmap(path,mode="w+",dtype=float,shape=(*shape,WIDTH))
    start = time.perf_counter()
    t,c,r = axes
    for j in range(0,len(t),4):
        where = (t[j:j+4],c,r)
        buf = batch(pool,exe,steps,mesh(where))
        data[j:j+4] = buf.reshape(-1,len(c),len(r),WIDTH)
        done = min(j+4,len(t))
        if done%20==0 or done==len(t):
            print(name,done,"of",len(t),"elapsed",round(time.perf_counter()-start,2),
                  "s",flush=True)
    data.flush()
    print(name,"max ledger",float(load(folder,name,axes)[...,-1].max()),flush=True)


def run(exe,folder,jobs,names):
    support()
    require(1<=jobs<=32,"Choose 1 to 32 workers")
    folder.mkdir(exist_ok=True,parents=True)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for name in names:
            if name=="control":
                for steps in (20,40):
                    triples = np.asarray(CHECKS+STIFF)
                    result = batch(pool,exe,steps,triples)
                    same = triples[:,2]==1.
                    old = evaluate(exe,steps,triples[same,:2])
                    require(np.array_equal(old,np.delete(result[same],[2,9,10],axis=1)),
                            "Changed two-dimensional observation")
                    with (folder/f"control-{steps}.npy").open("xb") as f:
                        np.save(f,result,allow_pickle=False)
                    print("controls",steps,len(result),"exact matches",sum(same),flush=True)
            else:
                execute(pool,exe,folder,name,axes_of(name))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("--jobs",type=int,default=1)
    studies = ["control","median","integral","q95","q05"]
    p.add_argument("--only",nargs="+",choices=studies,default=studies)
    args = p.parse_args()
    run(args.exe.resolve(),args.folder,args.jobs,args.only)
