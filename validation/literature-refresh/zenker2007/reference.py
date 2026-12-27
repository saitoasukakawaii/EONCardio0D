"""Reduced pressure-coordinate reference, independent of EON's integration.

No input from a native trajectory. The unknowns are Pa, ED and ES, plus
effector S only in the closed loop. Reconstruct Vv from the volume ledger.
"""
import math
import numpy as np
from scipy.integrate import solve_ivp
from scipy.special import expit

from spec import BREAKS as TIMES, CONSTANTS, NAMES, RATES, TOLERANCE

P0, K, V0 = CONSTANTS["text_s1"]
VOLUMES = np.tile(np.arange(3000.,8001.,100.),6)
LOGS = np.repeat(np.arange(-2.,1.,.5),51)
LIMITS = np.array([TOLERANCE[name] for name in NAMES])


def evaluate(pressure, ed, es, s, total, factor, resistance=1.):
    arterial = 4*pressure + 700
    venous = total - arterial
    pv = (venous-3100+400*s)/111.11
    hr = (40+140*s)/60
    co = hr*(ed-es)
    cap = (pressure-pv)/(resistance*1.067*(.5+1.5*s))
    work = factor*69*(.5+1.5*s)/1.33
    load = pressure - P0*np.expm1(K*(ed-V0))
    # Saturate at V0 if no positive work is required.
    es_new = np.maximum(V0, ed-work*(ed-V0)/np.where(load>0,load,1.))
    es_new = np.where(load>0,es_new,V0)
    # Corrected passive filling equation integrated relative to starting
    # volume, avoiding the logarithm of a negative equilibrium pressure.
    gap = pv - P0*np.expm1(K*(es-V0))
    head = P0 + np.where(gap>0,pv,0.)
    elapsed = 1/hr - .8/3
    proportion = np.maximum(gap,0)/head
    ed_new = es - np.log1p(proportion*np.expm1(-K*head*elapsed/.0025))/K
    derivative = [(co-cap)/4, (ed_new-ed)*hr, (es_new-es)*hr]
    observables = (es,ed,arterial,venous,s,pressure,pv,hr*60,co,ed-es,ed_new-es_new,cap)
    return derivative, observables


def solve(rhs, span, state, times, max_step, method):
    sol = solve_ivp(rhs,span,state,method=method,rtol=2e-12,atol=1e-12,
                    t_eval=times,max_step=max_step)
    if not sol.success or not np.isfinite(sol.y).all() or not np.array_equal(sol.t,times):
        raise RuntimeError(sol.message)
    return sol.y


def curves():
    # Each block is independent. Solving a single stacked IVP shares only
    # the adaptive steps, with no cross-volume coupling in the equations.
    shape = VOLUMES.shape
    s = np.full(shape,.5)
    scale = np.power(10.,LOGS)
    initial = np.r_[(VOLUMES*(7/36)-700)/4, np.full(shape,3*V0), np.full(shape,2*V0)]

    def rhs(_,y):
        rate,_ = evaluate(*np.split(y,3),s,VOLUMES,scale)
        return np.concatenate(rate)

    result = solve(rhs,(0,600),initial,[600.],.25,"DOP853")
    _,values = evaluate(*np.split(result[:,-1],3),s,VOLUMES,scale)
    return np.column_stack(values)


def fluid(step=1., method="DOP853"):
    chunks = []
    total = 4825.
    state = np.array([(total*(7/36)-700)/4, 3*V0, 2*V0, .5])
    for a,b,q in zip(TIMES,TIMES[1:],RATES):
        def rhs(t,y):
            rate,_ = evaluate(*y,total+q*(t-a),1.)
            rate.append(2*math.pi*.008*(expit((70-y[0])*4.595119850/25)-y[3]))
            return rate
        t = np.linspace(a,b,round((b-a)/step)+1)
        result = solve(rhs,(a,b),state,t,.5,method)
        _,values = evaluate(*result,total+q*(t-a),1.)
        chunks.append(np.column_stack(values)[int(a>0):])
        state = result[:,-1]
        total += q*(b-a)
    return np.vstack(chunks)
