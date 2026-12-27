"""Independent pressure-coordinate check of the two finite-time observations."""
import math
from pathlib import Path
import sys

import numpy as np
from scipy.integrate import solve_ivp
from scipy.special import expit

from design import ANSWERS, BALANCE_LIMIT, COLUMNS, WIDTH, require
sys.path.insert(1,str(Path(__file__).resolve().parents[1]))
from reference import V0, evaluate


def reference(pairs,method="DOP853",max_step=.25,details=False):
    require(pairs.ndim==2 and pairs.shape[1] in (2,3),"Expected pairs or triples")
    totals,scale = pairs[:,:2].T
    resistance = pairs[:,2] if pairs.shape[1]==3 else 1.
    state = np.concatenate([(totals*7/36-700)/4,*[np.full(len(pairs),x) for x in (3*V0,2*V0,.5)]])
    result = []
    for a,b,q in ((0,240,0.),(240,360,1500/120),(360,480,0.)):
        def rhs(t,y):
            pa,ed,es,s = np.split(y,4)
            rate,_ = evaluate(pa,ed,es,s,totals+(t-a)*q,scale,resistance)
            drive = .016*math.pi*(expit((70-pa)*4.595119850/25)-s)
            return np.concatenate([*rate,drive])
        sol = solve_ivp(rhs,(a,b),state,method=method,rtol=2e-12,atol=1e-12,
                        max_step=max_step,t_eval=[b])
        require(sol.success and sol.t[-1]==b and np.isfinite(sol.y).all(),sol.message)
        state = sol.y[:,-1]
        totals = totals+q*(b-a)
        if b in (240,480):
            if details:
                _,obs = evaluate(*np.split(state,4),totals,scale,resistance)
                result.append(np.column_stack(obs[5:9]))  # Pa, Pv, bpm and flow
            else:
                result.append(state[:len(pairs)])
    return np.stack(result,axis=1)


def compare(folder):
    pairs = np.asarray(ANSWERS)
    target = reference(pairs)
    result = {"samples":len(pairs)}
    for step in (20,40):
        with (folder/f"check-{step}.csv").open(encoding="ascii") as stream:
            require(stream.readline().strip()==COLUMNS,"Check schema")
            x = np.loadtxt(stream,delimiter=",")
        require(x.shape==(len(pairs),WIDTH) and np.isfinite(x).all() and np.array_equal(x[:,:2],pairs)
                and np.all((0<=x[:,-1])&(x[:,-1]<=BALANCE_LIMIT)),"Incomplete pressure check")
        error = abs(x[:,2:4]-target)
        result[str(step)] = dict(peak=error.max(axis=0).tolist(),index=error.argmax(axis=0).tolist(),
                                 ledger=float(x[:,-1].max()))
    return result
