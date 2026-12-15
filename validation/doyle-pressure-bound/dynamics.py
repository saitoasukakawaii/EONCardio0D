"""06F. Bounded minimax search over the unresolved 06E cells."""
from fractions import Fraction as F
from itertools import product
import json
import sys

import numpy as np
from scipy.integrate import solve_ivp
from scipy.linalg import expm
from scipy.optimize import minimize

from bound import SOURCE, verify_source
from joint import classify, envelope
from moment import limits

sys.path.insert(0, str(SOURCE.parent))
from doyle2021 import TARGETS, parameters, matrix, flow

TARGET = TARGETS["failing"]
KEYS = ("PAs", "PAd", "PAmean", "Ppa", "Pp", "COl", "SVl", "LVEDV")
GOAL = np.array([TARGET[k] for k in KEYS])


DEFAULT_FILLING = (1.2, .028, .7)


def model(x, filling=DEFAULT_FILLING):
    p = parameters("failing")
    p["R"][1] *= np.exp(x[0])
    p["Cs"][0] *= np.exp(x[1])
    p["C"][2] *= x[2]
    p["R"][2:4] *= x[3]
    p["R"][4], p["Cd"][0], d = filling
    if not (p["R"][4] > 0 and p["Cd"][0] > 0 and 0 < d < 1):
        raise ValueError("invalid filling parameters")
    return p


def orbit(x, liters, filling=DEFAULT_FILLING):
    """Integrate pulmonary pressure alongside the four affine volume states."""
    p = model(x, filling)
    d = filling[2]
    maps = []
    for systole, fraction in ((False, d), (True, 1-d)):
        a = np.zeros((6, 6))
        a[:5, :5] = matrix(p, systole)
        a[5, 3:5] = np.array([1., -p["V0"][2]])/p["C"][2]
        maps.append(expm(a*(fraction*p["T"])))
    cycle = maps[1] @ maps[0]
    lhs = np.eye(4)-cycle[:4, :4]
    lhs[-1] = 1
    u = np.linalg.solve(lhs, np.r_[cycle[:3, 4], liters])
    start = np.r_[u, 1., 0.]
    ed = maps[0] @ start
    end = cycle @ start
    pas = (ed[0]-p["bs"][0])/p["Cs"][0]
    pad = (ed[1]-p["V0"][0])/p["C"][0]
    sv = ed[0]-u[0]
    q = sv/p["T"]
    pp = end[5]/p["T"]
    values = np.array([pas, pad, .3*pas+.7*pad, pp+p["R"][3]*q, pp, q, sv, ed[0]])
    return values, u


def search(cp, r, liters):
    bounds = [(-.1, .1), (-.1, .1), tuple(map(float, cp)), tuple(map(float, r))]
    def margins(y):
        errors = orbit(y[:4], liters)[0]/GOAL-1
        return np.r_[y[4]-errors, y[4]+errors]

    runs = []
    for a, b in ((0., 0.), (.06, -.06)):
        x = np.array([a, b, np.mean(bounds[2]), np.mean(bounds[3])])
        t = max(abs(orbit(x, liters)[0]/GOAL-1))
        fit = minimize(lambda y: y[4], np.r_[x, t], method="SLSQP",
                       bounds=bounds+[(0., None)],
                       constraints={"type": "ineq", "fun": margins},
                       options={"maxiter": 160, "ftol": 1e-10})
        if not fit.success or np.min(margins(fit.x)) < -1e-7:
            raise ArithmeticError((cp, r, liters, fit.message, fit.x))
        runs.append((float(max(abs(orbit(fit.x[:4], liters)[0]/GOAL-1))), fit.x[:4]))
    return min(runs, key=lambda item: item[0])[1], [v for v, _ in runs]


def replay(x, liters, filling=DEFAULT_FILLING):
    """Explicit branch flows and DOP853, including both sides of the switch."""
    values, start = orbit(x, liters, filling)
    p = model(x, filling)
    d = filling[2]
    y = np.r_[start, np.zeros(5)]
    peak, trough, min_flow, min_volume, drift = -np.inf, np.inf, np.inf, np.inf, 0.
    for systole, fraction in ((False, d), (True, 1-d)):
        def rhs(t, state):
            dv, obs = flow(p, systole, state[:4])
            weight = 1-t/dt if systole else t/dt
            return np.r_[dv, obs[1:4], weight*obs[5], weight*obs[7]]

        dt = fraction*p["T"]
        sol = solve_ivp(rhs, (0., dt), y, method="DOP853", atol=1e-13, rtol=1e-11,
                        t_eval=np.linspace(0., dt, 501))
        if not sol.success:
            raise ArithmeticError(sol.message)
        y = sol.y[:, -1]
        if not systole:
            edv = y[0]
        volumes = sol.y[:4].T
        obs = np.array([flow(p, systole, v)[1] for v in volumes])
        peak = max(peak, obs[:, 0].max())
        trough = min(trough, obs[:, 0].min())
        min_flow = min(min_flow, obs[:, 3:].min())
        min_volume = min(min_volume, volumes.min())
        drift = max(drift, np.max(abs(volumes.sum(axis=1)-liters)))
    closure = max(abs(y[:4]-start))
    pa, pp, co = y[4:7]/p["T"]
    incoming, outgoing = y[7:]/y[6]
    window = limits(*(F(str(v)) for v in filling))
    if (outgoing < float(window["outflow_moment_min"])-1e-9 or
            incoming > float(window["inflow_moment_max"])+1e-9):
        raise ArithmeticError("moment inequality violated")
    predicted = ((edv-y[8])/p["Cd"][0]+p["R"][4]*co/d
                 + (1-d)*(y[7]-y[8])/p["C"][2])
    np.testing.assert_allclose(predicted, pp, rtol=0, atol=1e-8)
    rebuilt = np.array([peak, trough, .3*peak+.7*trough, pa, pp, co, y[6], edv])
    np.testing.assert_allclose(rebuilt, values, rtol=1e-8, atol=1e-10)
    if not (closure < 1e-9 and drift < 1e-10 and min_flow >= -1e-8 and min_volume > 0):
        raise ArithmeticError((x, closure, drift, min_flow, min_volume))
    errors = rebuilt/GOAL-1
    return dict(incoming=float(incoming), outgoing=float(outgoing),
                values=dict(zip(KEYS, rebuilt.tolist())), signed_relative=dict(zip(KEYS, errors.tolist())),
                max_relative=float(max(abs(errors))), within_5pct=bool(max(abs(errors)) <= .05),
                closure_L=float(closure), drift_L=float(drift), min_flow_L_min=float(min_flow),
                min_volume_L=float(min_volume), replay_difference=float(max(abs(rebuilt-values)/GOAL)))


def run():
    sha, doi = verify_source()
    edges = [F(i, 100) for i in range(90, 111, 5)]
    bands = list(zip(edges, edges[1:]))
    rows = []
    for cp, r in product(bands, repeat=2):
        bounds = envelope(cp, r)
        for ml in (4950, 5000, 5050):
            status = classify(bounds, (F(ml),)*2)
            row = dict(ml=ml, cp=list(map(float, cp)), series=list(map(float, r)), screen=status)
            if status == "unresolved":
                x, scores = search(cp, r, ml/1000)
                row.update(coordinates=x.tolist(), start_scores=scores, replay=replay(x, ml/1000))
            rows.append(row)
    best = {}
    for ml, expected in ((4950, 0), (5000, 8), (5050, 16)):
        checked = [row for row in rows if row["ml"] == ml and "replay" in row]
        if len(checked) != expected or any(row["replay"]["within_5pct"] for row in checked):
            raise ArithmeticError("review screening or filling bound")
        if checked:
            best[ml] = min(row["replay"]["max_relative"] for row in checked)
    window = limits()
    if window["Pp_ceiling_mmHg"] >= window["Pp_required_mmHg"]:
        raise ArithmeticError("lost strict separation")
    return dict(schema_version=1, best_local_error_by_ml=best, doi=doi, source_sha256_lf=sha, targets=TARGET,
                coordinates=["log_Rc", "log_Cls", "Cp_scale", "series_scale"],
                scope="periodic_forward_continuous_06E_box", paper_requalified=False,
                moment_bounds_exact={k: str(v) for k, v in limits().items()},
                moment_bounds={k: float(v) for k, v in limits().items()}, rows=rows)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
