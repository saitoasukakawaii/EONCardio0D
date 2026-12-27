"""Independent work integral from accepted pressure-state DOP853 segments."""
import argparse
import sys
from pathlib import Path

import numpy as np
from numpy.polynomial.legendre import leggauss

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pressure import solve
from spec import require

ANCHORS = (220,500)


def quadrature(sol,n):
    # Evaluate P_LV (Q_AV - Q_MV) at Gauss nodes in each accepted step.
    xi,w = leggauss(n)
    h = np.diff(sol.t)/2
    nodes = sol.t[:-1,None]+h[:,None]*(1+xi)
    p = sol.sol(nodes.ravel())
    def valve(drop):
        return np.where(drop>=0,drop/.005,drop/5.)
    integrand = p[0]*(valve(p[0]-p[1])-valve(p[10]-p[0]))
    return h@(integrand.reshape(-1,n)@w)


def compute(path,progress=True):
    intervals = {key:[] for key in ANCHORS}

    def visit(index,beat,sol):
        for anchor,parts in intervals.items():
            if beat[0]>=anchor and (not parts or index==parts[0][0]):
                parts.append((index,beat,sol))

    info = solve(0,seconds=700,visit=visit,progress=progress)
    results = {}
    for anchor,parts in intervals.items():
        index,beat,_ = parts[0]
        start,period,_,_ = beat
        require(info["events"][index-1,0]<anchor<=start,"first complete reference beat")
        require(parts[0][2].t[0]==start and parts[-1][2].t[-1]==start+period,"loop extent")
        times = np.linspace(start,start+period,8193)
        end = np.array([s.t[-1] for _,_,s in parts])
        bins = np.searchsorted(end,times)
        y = np.hstack([s.sol(times[bins==i]) for i,(_,_,s) in enumerate(parts)])
        work = [sum(quadrature(s,n) for _,_,s in parts) for n in (8,16)]
        require(len(times)==y.shape[1] and np.isfinite(y).all(),"dense pressure samples")
        results[f"loop{anchor}"] = np.column_stack((times,y[11],y[0]))
        results[f"info{anchor}"] = (index,*work)
        print("pressure",anchor,index,"Gauss 8/16",*work,flush=True)

    with path.open("xb") as stream:
        np.savez(stream,**results)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    compute(p.parse_args().output)
