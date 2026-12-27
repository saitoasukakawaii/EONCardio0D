"""Conditional Fig. 4 parameter inference. This is a within-figure experiment.

Only times 0..550 ms enter the numerical fit. The *choice* of activation law,
timing fractions, pressure scale and direction was informed by the whole figure.
Predictions are forward trajectories, never restarted at the train/test boundary.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from common import (L, PANELS, ROOT, RO, UNIT, VALVES, VESSELS, check,
                    grid, integral, write)
from loop import (EDGES, NODES, PASSIVE, T_FIG, config, evaluate, execute, flows, graphic,
                  independent, pressures, solution)

CUT = 551
OPEN = 5.e-5  # W. Small valve dissipation alone cannot identify the flow direction.


def rms(a):
    return float(np.sqrt(np.mean(a*a)))


def fit(t, d):
    check(t[-1] == .55 and len(t) == CUT and all(len(y) == CUT for y in d.values()), "fit set")
    resistance = {}
    for k in VESSELS:
        slope, _ = np.polyfit(d["loss_"+k], d["K_"+k], 1)
        resistance[k] = float(.5*L[k]/slope)

    def residual(z):
        # Positive stressed volume root, up to an unknown passive pressure at t=0.
        v = {k: np.sqrt((z[i]/PASSIVE[k])**2 + 2*(d["E_"+k]-d["E_"+k][0])/(UNIT*PASSIVE[k]))
             for i, k in enumerate(NODES)}
        p = pressures(t, v, T_FIG, graphic(z[-1]))
        errors = []
        for i, k in enumerate(EDGES):
            head = p[NODES[i]]-p[NODES[(i+1) % 8]]
            loss = d["loss_"+k]
            if k in VALVES:
                fwd = np.sqrt(loss*RO/UNIT)
                # When direction is indeterminate, use just a one-sided bound.
                err = np.where(loss > OPEN, head-fwd, np.maximum(0., head-fwd))
            else:
                q = np.sqrt(loss/(UNIT*resistance[k]))
                err = head-resistance[k]*q-L[k]*np.gradient(q, t)
            errors.append(err[:-1])  # last training point used for centered differences
        return np.concatenate(errors)

    lower = [np.sqrt(2*PASSIVE[k]*(d["E_"+k][0]-np.min(d["E_"+k]))/UNIT)
             for k in NODES]+[-.005]
    initial = [7., 12., 86., 35., 4., 6.4, 15., 14., 0.]
    sol = least_squares(residual, initial, bounds=(lower, [np.inf]*8+[.005]),
                        x_scale="jac", ftol=1.e-12, gtol=1.e-11, xtol=1.e-12)
    check(sol.success and np.isfinite(sol.x).all(), sol.message)
    init = {k: float(sol.x[i]/PASSIVE[k]) for i, k in enumerate(NODES)}
    init.update({"Q_"+k: float(np.sqrt(d["loss_"+k][0]/(UNIT*resistance[k]))) for k in VESSELS})
    return init, resistance, float(sol.x[-1]), rms(sol.fun)


def compare(observed, predicted):
    rows = []
    for k, y in observed.items():
        span = float(np.ptp(y))
        e = predicted[k]-y
        if k in PANELS["stored"]:
            e = e-e[0]
        check(span > 0 and np.isfinite(e).all(), k)
        rows.append(dict(field=k, unit="J" if k in PANELS["stored"] else "W",
                         span=span, rms_fit=rms(e[:CUT]), rms_later=rms(e[CUT:]),
                         rms_all=rms(e), max_abs=float(np.max(np.abs(e))),
                         relative_later=rms(e[CUT:])/span, relative_all=rms(e)/span))
    return rows


def summarize(t, v, p, d):
    sa = p["SA"]
    sv = float(np.ptp(v["LV"]))
    factor = 86.4/t[-1]
    mean = integral(t, sa)/t[-1]
    approx = (float(np.max(sa))+2.*float(np.min(sa)))/3.
    return dict(total_kJ_day=factor*integral(t, d["active"]),
                LV_kJ_day=factor*integral(t, d["act_LV"]),
                RV_kJ_day=factor*integral(t, d["act_RV"]),
                atria_kJ_day=factor*integral(t, d["act_LA"]+d["act_RA"]),
                SV_ml=sv, mean_mmHg=mean, approx_mmHg=approx,
                eq22_kJ_day=mean*sv*factor*UNIT, approx_kJ_day=approx*sv*factor*UNIT)


def with_start(data, init, timing, reverse=False, period=T_FIG):
    v, p, q = solution(data, reverse)
    v0 = {k: init[k] for k in NODES}
    p0 = pressures(0., v0, period, timing)
    q0 = flows(p0, {k: init["Q_"+k] for k in VESSELS}, reverse)
    return tuple({k: np.r_[start[k], a] for k, a in raw.items()}
                 for start, raw in ((v0, v), (p0, p), (q0, q)))


def run(exe, out):
    time, values = grid()
    t = np.arange(834)*.001  # use the nominal 1 ms clock for solving the equations
    check(np.max(np.abs(t-time)) < 5.e-7, "time conversion")
    d = {k: np.asarray(y) for k, y in values.items()}
    init, resistance, delay, err = fit(t[:CUT], {k: y[:CUT] for k, y in d.items()})
    timing = graphic(delay)
    write(out/"inference.csv", [dict(train_end_s=t[CUT-1], n_train=CUT,
                                    n_later=len(t)-CUT, delay_s=delay, head_rms_mmHg=err,
                                    **{"R_"+k: v for k, v in resistance.items()}, **init)])
    reference = independent(t, init, timing, T_FIG, resistance)
    steps, summary = [], []
    for stride in (0, 5, 10, 20):
        if stride:
            case = config(init, timing, T_FIG, resistance, duration_s=.833,
                          total_steps=833*stride, sample_every=stride)
            rep, data = execute(exe, case, "--energy")
            check(rep["samples"] == 833 and np.max(np.abs(data["time_s"]-t[1:])) < 1.e-10,
                  "EON sampling")
            state = with_start(data, init, timing)
            e = rep["energy"]
            check(e["substeps"] == 833*stride and e["evaluations"] == 4*833*stride,
                  "stage coverage")
            errors = [max(float(np.max(np.abs(a[k]-b[k]))) for k in a)
                      for a, b in zip(state, reference)]
            steps.append(dict(dt_us=1000//stride, volume_error_ml=errors[0],
                              pressure_error_mmHg=errors[1], flow_error_ml_s=errors[2],
                              inventory_error_ml=rep["volume_max_residual_ml"],
                              stage_kJ_day=86.4*e["active_j"]/e["duration_s"],
                              stored_change_J=e["stored_change_j"],
                              net_J=e["active_j"]-e["loss_j"],
                              balance_error_J=e["balance_error_j"],
                              max_stage_error_W=e["max_stage_error_w"]))
            if stride == 10:
                (out/"inferred.json").write_text(json.dumps(case, allow_nan=False, indent=2)+"\n",
                                                encoding="utf-8")
        else:
            state = reference
        v, p, q = state
        y = evaluate(v, p, q, resistance)
        model = "DOP853" if not stride else f"RK4_{1000//stride}us"
        summary.append(dict(method=model, **summarize(t, v, p, y)))
        if stride == 10:
            rows = compare(d, y)
            write(out/"prediction.csv", rows)
            write(out/"volume.csv", [dict(node=k, start_stressed_ml=v[k][0],
                                         end_stressed_ml=v[k][-1], change_ml=v[k][-1]-v[k][0],
                                         flow_integral_ml=integral(t, q[EDGES[j]]))
                                     for j, k in enumerate(NODES)])
            print(f"max later RMS/global range {max(r['relative_later'] for r in rows):.5%}")
    write(out/"forward.csv", summary)
    write(out/"steps.csv", steps)
    print(steps[-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT/"explore")
    args = parser.parse_args()
    run(args.exe.resolve(), args.out)
