"""Compute finite-time and equilibrium observations on the fixed audit grids."""
import argparse
import concurrent.futures
import io
import math
from pathlib import Path
import subprocess
import time

import numpy as np
from design import (ANSWERS, BALANCE_LIMIT, C_BINS, COLUMNS, COLUMNS3, GRID, SOURCES, VARIANTS,
                    WIDTH, ranges, require)


def cells(lo,hi,n):
    edges = np.linspace(lo,hi,n+1)
    return .5*(edges[:-1]+edges[1:]), np.diff(edges)


def quadrature(stride=1):
    t,dt = cells(825,8825,480//stride)
    levels = [cells(a,b,n//stride) for a,b,n in C_BINS]
    c,dc = (np.concatenate(seq) for seq in zip(*levels))
    return t,c,dt,dc


def image_grid(code,variant):
    low,high,first,last = ranges(code,variant)
    if variant=="center":
        return cells(low,high,50)[0],cells(first,last,50)[0]
    return np.linspace(low,high,51),np.linspace(first,last,51)


def mesh(t,c):
    return np.column_stack((np.repeat(t,len(c)),np.tile(c,len(t))))


def evaluate(exe,steps,pairs):
    dims = pairs.shape[1]
    require(dims in (2,3) and len(pairs)>0,"Expected pairs or triples")
    protocol,columns = ("challenge",COLUMNS) if dims==2 else ("challenge3",COLUMNS3)
    buf = io.StringIO()
    np.savetxt(buf,pairs,fmt="%.17g")
    result = subprocess.run([exe,protocol,"text_s1",str(steps)],input=buf.getvalue(),
                            text=True,capture_output=True)
    require(result.returncode==0,(pairs[0],pairs[-1],result.stderr.strip()))
    raw = io.StringIO(result.stdout)
    require(raw.readline().strip()==columns,"Changed CSV schema")
    table = np.loadtxt(raw,delimiter=",",ndmin=2)
    require(table.shape==(len(pairs),len(columns.split(","))) and np.isfinite(table).all(),
            "Invalid native result")
    require(np.array_equal(table[:,:dims],pairs),"Parameter order")
    require(np.all((table[:,-1]>=0)&(table[:,-1]<=BALANCE_LIMIT)),"Volume drift")
    return table


def batch(pool,exe,steps,pairs):
    def solve(params):
        return evaluate(exe,steps,params)
    groups = np.array_split(pairs,math.ceil(len(pairs)/512))
    return np.vstack(list(pool.map(solve,groups)))


def run(exe,output,jobs):
    require(1<=jobs<=32,"Choose 1 to 32 workers")
    output.mkdir(parents=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        def execute(name,t,c):
            start = time.perf_counter()
            pairs = mesh(t,c)
            data = batch(pool,exe,20,pairs).reshape(len(t),len(c),WIDTH)
            np.save(output/f"{name}.npy",data,allow_pickle=False)
            print(name,len(pairs),"ledger",float(data[:,:,-1].max()),
                  "seconds",round(time.perf_counter()-start,2),flush=True)
        for step in (20,40):
            test = evaluate(exe,step,np.asarray(ANSWERS))
            np.savetxt(output/f"check-{step}.csv",test,header=COLUMNS,delimiter=",",
                       comments="",fmt="%.17g")
        for code in SOURCES:
            for variant in VARIANTS:
                execute(code+"-"+variant,*image_grid(code,variant))
        execute(GRID,*quadrature()[:2])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--jobs",type=int,default=1)
    args = parser.parse_args()
    run(args.exe.resolve(),args.output,args.jobs)
