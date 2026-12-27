"""Equation-level 0D reference in pressure/flow and stressed-volume coordinates."""
import csv
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from common import C, CHAMBERS, EA, EP, L, R, RC, RO, UNIT, VALVES, VESSELS, check

# Directed cycle. The branch with index i leaves node i.
NODES = ("LA", "LV", "SA", "SV", "RA", "RV", "PA", "PV")
EDGES = ("MV", "AV", "SA", "SV", "TV", "PValve", "PA", "PV")
V0 = dict(LA=4., LV=10., RA=4., RV=10.)  # LV origin arbitrary
PASSIVE = dict(EP, **{k: 1./c for k, c in C.items()})
TABLE = dict(LA=(.6, .104, .68), RA=(.56, .064, .64),
             LV=(0., .272, .12), RV=(0., .272, .12))
T_FIG = 60./72.


def graphic(delay):
    """Candidate timings suggested by Fig. 4, not Table 3."""
    ventricle = (delay % T_FIG, .34*T_FIG, .17*T_FIG)
    atrium = ((.8*T_FIG+delay) % T_FIG, .17*T_FIG, .17*T_FIG)
    return dict(LA=atrium, RA=atrium, LV=ventricle, RV=ventricle)


def active_e(k, t, period, timing):
    start, rise, fall = timing[k]
    x = (t-start) % period
    if np.ndim(x) == 0:
        if x < rise:
            return .5*EA[k]*(1.-math.cos(math.pi*x/rise))
        if x < rise+fall:
            return .5*EA[k]*(1.+math.cos(math.pi*(x-rise)/fall))
        return 0.
    return .5*EA[k]*np.where(x < rise, 1.-np.cos(np.pi*x/rise),
                             np.where(x < rise+fall, 1.+np.cos(np.pi*(x-rise)/fall), 0.))


def pressures(t, v, period, timing):
    return {k: (PASSIVE[k]+(active_e(k, t, period, timing) if k in EP else 0.))*v[k]
            for k in NODES}


def flows(p, rates, reverse):
    q = dict(rates)
    for i, k in enumerate(EDGES):
        if k in VALVES:
            dp = p[NODES[i]]-p[NODES[(i+1) % 8]]
            q[k] = dp/np.where(dp < 0 if reverse else dp > 0, RO, RC)
    return q


def evaluate(v, p, q, resistance):
    """Signed Eq. (13) and components as plotted (loss panel is magnitudes)."""
    d = {}
    dv = {k: q[EDGES[i-1]]-q[EDGES[i]] for i, k in enumerate(NODES)}
    for i, k in enumerate(EDGES):
        head = p[NODES[i]]-p[NODES[(i+1) % 8]]
        d["E_"+NODES[i]] = .5*UNIT*PASSIVE[NODES[i]]*v[NODES[i]]**2
        if k in VALVES:
            d["loss_"+k] = UNIT*head*q[k]
        else:
            d["K_"+k] = .5*UNIT*L[k]*q[k]**2
    for k in CHAMBERS:
        d["act_"+k] = -UNIT*(p[k]-EP[k]*v[k])*dv[k]
    d["M"] = sum(d["E_"+k] for k in NODES)+sum(d["K_"+k] for k in VESSELS)
    d["active"] = sum(d["act_"+k] for k in CHAMBERS)
    for k in VESSELS:
        d["loss_"+k] = UNIT*resistance[k]*q[k]**2
    d["dissipated"] = -sum(d["loss_"+k] for k in EDGES)
    d["dM"] = d["active"]+d["dissipated"]
    return d


def independent(t, init, timing, period, resistance=R, reverse=False):
    """Continuous 12-state model. No EON output used as initial conditions."""
    from scipy.integrate import solve_ivp

    def rhs(s, y):
        p = [(PASSIVE[k]+(active_e(k, s, period, timing) if k in EP else 0.))*y[i]
             for i, k in enumerate(NODES)]
        dp = [a-b for a, b in zip(p, p[1:]+p[:1])]
        q, deriv = [], []
        for i, k in enumerate(EDGES):
            if k in VALVES:
                q.append(dp[i]/(RO if (dp[i] < 0 if reverse else dp[i] > 0) else RC))
            else:
                flow = y[8+len(deriv)]
                q.append(flow)
                deriv.append((dp[i]-resistance[k]*flow)/L[k])
        return [q[i-1]-q[i] for i in range(8)]+deriv

    y0 = [init[k] for k in NODES]+[init["Q_"+k] for k in VESSELS]
    sol = solve_ivp(rhs, (0., t[-1]), y0, t_eval=t, method="DOP853",
                    rtol=2.e-11, atol=1.e-11, max_step=.001)
    check(sol.success and len(sol.t) == len(t), sol.message)
    v = dict(zip(NODES, sol.y[:8]))
    p = pressures(t, v, period, timing)
    q = flows(p, dict(zip(VESSELS, sol.y[8:])), reverse)
    return v, p, q


def config(init, timing, period, resistance=R, reverse=False, **settings):
    """Finite closed resistance via a linear leak parallel to a directed diode."""
    modules = []
    for i, k in enumerate(NODES):
        target = NODES[(i+1) % len(NODES)]
        if k in EP:
            start, rise, fall = timing[k]
            modules.append(dict(type="Chamber", name=k, activation="cosine", Ep=EP[k], Ea=EA[k],
                                V0=V0[k], Vinit=V0[k]+init[k], start=start, rise=rise, fall=fall))
            name = EDGES[i]
            pair = [k, target] if not reverse else [target, k]
            modules.append({"type": "Valve", "name": name+"_open", "from": pair[0], "to": pair[1],
                            "R": 1./(1./RO-1./RC)})
            modules.append({"type": "R", "name": name+"_leak", "from": k, "to": target, "R": RC})
        else:
            modules.append({"type": "RCL", "name": k, "from": k, "to": target, "C": C[k],
                            "R": resistance[k], "L": L[k], "Vinit": init[k], "Qinit": init["Q_"+k]})
    return dict(title="Regazzoni 0D energy comparison", hr=60./period, integrator="rk4",
                modules=modules, **settings)


def execute(exe, case, *flags):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/"energy.json"
        path.write_text(json.dumps(case, allow_nan=False, indent=2)+"\n", encoding="utf-8")
        dest = path.parent/"out"
        run = subprocess.run([exe, path, "--out", dest, *flags], text=True, capture_output=True)
        check(run.returncode in (0, 2), run.stderr)
        report = json.loads(run.stdout)
        check(report == json.loads((dest/path.name).read_text()), "stdout mismatch")
        with (dest/"energy.csv").open(encoding="utf-8", newline="") as stream:
            r = csv.DictReader(stream)
            values = np.asarray([list(map(float, row.values())) for row in r])
            data = dict(zip(r.fieldnames, values.T, strict=True))
        check(np.isfinite(values).all(), "nonfinite CSV")
    return report, data


def solution(data, reverse=False):
    v = {k: data["V_"+k]-V0.get(k, 0.) for k in NODES}
    p = {k: data["P_"+k] for k in NODES}
    q = {k: data["Q_"+k] for k in VESSELS}
    for k in VALVES:
        q[k] = data["Q_"+k+"_leak"]+(-1 if reverse else 1)*data["Q_"+k+"_open"]
    return v, p, q
