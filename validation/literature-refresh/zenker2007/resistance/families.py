"""Construct distinct parameter vectors for the same two synthetic observations."""
import argparse
import csv
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from trial import PA_LIMIT, require
from bounds import NEAR, RADIUS, TARGETS, verify
from grid import evaluate
from independent import reference

# Exploratory starting points, separate from either prior or grid.
STARTS = {40:((4800,.09),(4800,.033),(4800,.009),(4800,.0045)),
          50:((3800,.144),(3850,.10),(3800,.06),(3800,.03)),
          60:((3810,.42),(3650,.29),(3615,.14),(3615,.07)),
          70:((3570,.75),)*4}


def solve(exe,obs,initial,r):
    def residual(z):
        param = np.array([[1000*z[0],z[1],r]])
        return evaluate(exe,20,param)[0,3:5]-[25.,obs]
    t,c = initial
    fit = least_squares(residual,[t/1000,c],bounds=([3.4,1e-8],[9.5,3.5]),diff_step=1e-6,
                        xtol=2e-12,ftol=2e-12,gtol=2e-12,max_nfev=50)
    require(fit.success and np.linalg.norm(fit.fun)<1e-8,"No matching pair")
    return [1000*fit.x[0],fit.x[1],r]


def construct(exe,output):
    verify()
    params = [NEAR]
    targets = [[25,30]]
    for obs,rs in TARGETS.items():
        for initial,r in zip(STARTS[obs],rs):
            params.append(solve(exe,obs,initial,r))
            targets.append([25,obs])
    params = np.asarray(params)
    targets = np.asarray(targets)
    states = reference(params,details=True)
    a,b = (evaluate(exe,n,params) for n in (20,40))
    steady = a[:,5:7]
    require(RADIUS<np.linalg.norm(steady[0]-targets[0])<5.68,"Near boundary example")
    for values in (a[:,3:5],b[:,3:5],states[:,:,0]):
        require(np.max(abs(values[1:]-targets[1:]))<PA_LIMIT,"Finite-time witness")
        require(np.max(abs(values-states[:,:,0]))<PA_LIMIT,"Independent witness")
    print("Steady lower bound",RADIUS,"example",np.linalg.norm(steady[0]-targets[0]))
    for obs in TARGETS:
        sub = states[targets[:,1]==obs]
        print(obs,"HR range",np.ptp(sub[:,:,2],axis=0),"flow ratios",
              sub[:,:,3].max(axis=0)/sub[:,:,3].min(axis=0))
    columns = ["post","T","c","r","pa240_20","pa480_20","pa240_40","pa480_40",
               "steady_before","steady_after"]
    columns.extend(f"{channel}{t}" for t in (240,480) for channel in ("pa","pv","bpm","co"))
    with (output/"families.csv").open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(np.column_stack((targets[:,1],params,a[:,3:5],b[:,3:5],steady,
                                          states.reshape(len(params),-1))))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    construct(args.exe.resolve(),args.output)
