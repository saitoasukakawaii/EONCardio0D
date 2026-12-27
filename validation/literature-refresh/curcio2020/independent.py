"""Independent pressure-state replay of Curcio 2020 in L, min, mmHg (SciPy)."""
import argparse
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import root
from scipy.special import expit

from common import MODES, NAMES
from tables import columns, csvtext, require


def solve(subject, mode, tight=False):
    p = SimpleNamespace(**{k: float(v) for k, v in columns()[subject-1].items()})
    pv0 = (p.total-p.va_zero-p.ca*p.pa_set-(p.vv_min+p.vv_max)/2)/p.cv
    initial_ed = p.v0+4*(p.pa_set-pv0)/((p.r_max+p.r_min)*(p.hr_max+p.hr_min))
    initial = np.array([p.v0, initial_ed, p.pa_set, pv0, .5, 0.])
    refill = p.refill if mode == "nominal" else 0.
    rate = 0. if mode == "baseline" else -p.loss/(p.stop-p.start)
    beta = math.log(100)/p.sat

    def rhs(t, y, external):
        es, ed, pa, pv, se, _ = y
        ds = math.tau*p.cut*(expit(beta*(p.pa_set-pa))-se)
        hr = se*p.hr_max+(1-se)*p.hr_min
        flow = (pa-pv)/(se*p.r_max+(1-se)*p.r_min)
        dpa = ((ed-es)*hr-flow)/p.ca
        cap = refill*(pv0-pv)
        # dVv = Cv dPv + (Vun_min - Vun_max) dSE
        dpv = (external+cap-p.ca*dpa+(p.vv_max-p.vv_min)*ds)/p.cv
        delta = pa-p.p0*math.expm1(p.k*(ed-p.v0))
        es_next = p.v0
        if delta > 0:
            w = (p.work_min*(1-se)+p.work_max*se)*(ed-p.v0)
            es_next = max(p.v0, ed-w/delta)
        ed_next = es
        if pv > p.p0*math.expm1(p.k*(es-p.v0)) and hr > 0:
            # Integrate d(exp(-k*V))/dt directly, without shifting by V0.
            duration = 1/hr-.8/p.hr_max
            z = p.p0*math.exp(-p.k*p.v0)/(p.p0+pv)
            w = math.exp(-p.k*duration*(p.p0+pv)/p.rv)
            ed_next = -math.log(z+(math.exp(-p.k*es)-z)*w)/p.k
        return (hr*(es_next-es), hr*(ed_next-ed), dpa, dpv, ds, cap)

    def observables(y):
        es, ed, pa, pv, se, added = y
        hr = se*p.hr_max+(1-se)*p.hr_min
        return np.stack([pa, pv, hr, hr*(ed-es), 1000*es, 1000*ed, se, 1000*added], axis=-1)

    parts = []
    samples = []
    # Extra common nodes around the initial transient and the two events.
    ticks = sorted(set(q+j for q in [0, round(100*p.start), round(100*p.stop)]
                       for j in range(-50, 51) if q+j >= 0))
    probe_times = np.array(ticks)/100
    evaluations = 0
    y = initial
    bounds = [0, p.start, p.stop, p.tend]
    for start, stop, flow in zip(bounds, bounds[1:], (0., rate, 0.)):
        sol = solve_ivp(rhs, (start, stop), y, args=(flow,), method="DOP853",
                        dense_output=True, rtol=1e-12 if tight else 2e-11,
                        atol=2e-15 if tight else 2e-13)
        require(sol.success, sol.message)
        evaluations += sol.nfev
        times = np.arange(math.ceil(start), math.ceil(stop)+(stop == p.tend))
        parts.append(sol.sol(times))
        samples.append(sol.sol(probe_times[(probe_times >= start) & (probe_times < stop)]))
        y = sol.y[:, -1]

    state = np.concatenate(parts, axis=1)
    require(state.shape == (6, 501), "missing minute")
    _, _, pa, pv, se, added = state
    inventory = p.va_zero+pa*p.ca+pv*p.cv+p.vv_min*se+p.vv_max*(1-se)
    residual = inventory-p.total-added-rate*np.clip(np.arange(501)-p.start, 0, p.stop-p.start)
    error = 1000*max(abs(residual))
    require(error < 1e-6, "independent volume defect")
    eq = None
    if mode == "baseline":
        def balance(x):
            es, ed, pa, pv, se = x
            volume = p.va_zero+pa*p.ca+pv*p.cv+p.vv_min*se+p.vv_max*(1-se)
            des, ded, dpa, _, ds, _ = rhs(0, [*x, 0], 0)
            return [des, ded, p.ca*dpa, volume-p.total, ds/(math.tau*p.cut)]
        res = root(balance, initial[:5], options={"xtol": 1e-11})
        require(res.success and max(abs(np.asarray(balance(res.x)))) < 1e-9, res.message)
        eq = observables(np.r_[res.x, 0])
    probes = observables(np.concatenate(samples, axis=1))
    require(probes.shape == (len(ticks), len(NAMES)), "probe count")
    return observables(state), eq, evaluations, error, np.column_stack([probe_times, probes])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--tight", action="store_true", help="check sensitivity to DOP853 tolerances")
    args = parser.parse_args()
    args.directory.mkdir(exist_ok=True, parents=True)
    log = []
    for subject in range(1, 5):
        for mode in MODES:
            values, eq, evaluations, error, probes = solve(subject, mode, args.tight)
            f = args.directory / f"{subject}-{mode}.csv"
            f.write_text(csvtext(["minute", *NAMES], ([i, *v] for i, v in enumerate(values))),
                         encoding="utf8")
            (args.directory / f"{subject}-{mode}-probes.csv").write_text(
                csvtext(["minute", *NAMES], probes), encoding="utf8")
            if eq is not None:
                (args.directory / f"{subject}-equilibrium.csv").write_text(
                    csvtext(["minute", *NAMES], [[0, *eq]]), encoding="utf8")
            print(subject, mode, evaluations, f"volume error {error:.2g} mL", flush=True)
            log.append([subject, mode, evaluations, error])
    (args.directory / "stats.csv").write_text(
        csvtext(["subject", "mode", "nfev", "error_ml"], log), encoding="utf8")


if __name__ == "__main__":
    main()
