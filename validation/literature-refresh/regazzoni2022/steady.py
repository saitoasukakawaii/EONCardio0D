"""Run the two printed-law interpretations and the inferred candidate to periodicity."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from common import CHAMBERS, PANELS, R, ROOT, UNIT, VESSELS, check, grid, read, write
from loop import (NODES, TABLE, T_FIG, config, evaluate, execute, graphic, independent,
                  solution)

# Fixed, convenient starting distribution; only the sum is conserved.
START = dict(zip(NODES, (80., 140., 100., 2100., 60., 130., 155., 235.)))
START.update({"Q_"+k: 100. for k in VESSELS})
TARGET = dict(total=182.5, LV=155.9, RV=24.8, atria=1.8, eq22=152.4, approx=138.8)


def run(exe, out, explore):
    params = read(explore/"inference.csv")[0]
    inferred = {k: float(params["R_"+k]) for k in VESSELS}
    timing = graphic(float(params["delay_s"]))
    t, observed = grid()
    frame = float(read(ROOT/"figure/axes.csv")[0]["frame_s"])
    phase = np.asarray(t)/frame
    figure_power = float(read(ROOT/"measurements/daily.csv")[0]["observed_kJ_day"])/86.4
    history, match, shapes, reference = [], [], [], []
    for label, settings in (("table_forward", (TABLE, .8, R, False)),
                            ("table_literal", (TABLE, .8, R, True)),
                            ("inferred", (timing, T_FIG, inferred, False))):
        activation, period, resistance, reverse = settings
        for steps in (4096, 8192):
            scale = 1.
            for mode in ("baseline", "calibrated"):
                case = config({k: scale*v for k, v in START.items()}, *settings,
                              steps_per_cycle=steps, min_cycles=3, max_cycles=300,
                              stable_cycles=2, tol=1.e-8)
                rep, data = execute(exe, case, "--pv-work", "--energy")
                check(rep["converged"] and rep["stable_cycles"] >= 2 and
                      "CO_L_min" not in rep, label+" convergence/flow definition")
                energy = rep["energy"]
                v, p, q = solution(data, reverse)
                active = {u["node"]: u["active_j"] for u in energy["nodes"] if u["node"] in CHAMBERS}
                # LV volume extrema include the actual start, not a wrapped endpoint.
                chambers = {u["node"]: u for u in rep["pressure_volume"]["chambers"]}
                sv = chambers["LV"]["volume_span_ml"]
                sa = p["SA"]
                factor = 86.4/period
                daily = dict(total=energy["active_j"]*factor, LV=active["LV"]*factor,
                             RV=active["RV"]*factor, atria=(active["LA"]+active["RA"])*factor,
                             eq22=sv*float(np.mean(sa))*UNIT*factor,
                             approx=sv*float((np.max(sa)+2*np.min(sa))/3)*UNIT*factor)
                pv_error = max(abs(chambers[k]["path_work_j"]-active[k]+u["final_j"]-u["initial_j"])
                               for u in energy["nodes"] if (k := u["node"]) in CHAMBERS)
                # Direction in Eq. (7); include the linear leak, even when negative.
                net = float(np.mean(data["Mean_Q_AV_leak"]+
                                    (-1 if reverse else 1)*data["Mean_Q_AV_open"]))*period
                check(abs(net-period*float(np.mean(data["Mean_Q_SA"]))) < 1.e-4, "flow sign")
                history.append(dict(case=label, mode=mode, steps=steps, period_s=period,
                                    stressed_ml=scale*3000., cycles=rep["cycles"],
                                    phase_error=rep["beat_error"], net_AV_ml=net,
                                    volume_drift_ml=rep["volume_max_drift_ml"],
                                    active_J=energy["active_j"], loss_J=energy["loss_j"],
                                    change_J=energy["stored_change_j"],
                                    balance_error_J=energy["balance_error_j"],
                                    max_stage_error_W=energy["max_stage_error_w"],
                                    max_cumulative_error_J=energy["max_cumulative_error_j"],
                                    path_check_max_abs_J=pv_error,
                                    **{k+"_kJ_day": a for k, a in daily.items()}))
                if mode == "baseline":
                    scale = math.sqrt(TARGET["total"]/daily["total"])
                    continue
                check(abs(daily["total"]-TARGET["total"]) < .0001, label+" amplitude scaling")
                if steps != 8192:
                    continue
                out.mkdir(parents=True, exist_ok=True)
                (out/(label+".json")).write_text(json.dumps(case, allow_nan=False, indent=2)+"\n",
                                                 encoding="utf-8")
                for k in TARGET:
                    limit = max(.1, .01*TARGET[k])
                    match.append(dict(case=label, measure=k, printed_kJ_day=TARGET[k],
                                      predicted_kJ_day=daily[k], error_kJ_day=daily[k]-TARGET[k],
                                      threshold_kJ_day=limit, calibrated=int(k == "total"),
                                      within_limit="" if k == "total" else
                                      int(abs(daily[k]-TARGET[k]) <= limit)))
                # Shape only: normalize power by mean input and energy by work per beat.
                # No phase optimization. Wrap only the simulated periodic waveform.
                pred = evaluate(v, p, q, resistance)
                for k, source in observed.items():
                    y = np.asarray(source)
                    x = np.interp(phase, np.arange(steps+1)/steps, np.r_[pred[k][-1], pred[k]])
                    if k in PANELS["stored"]:
                        x, y = (x-x[0])/energy["active_j"], (y-y[0])/(frame*figure_power)
                    else:
                        x, y = x*period/energy["active_j"], y/figure_power
                    diff = x-y
                    shapes.append(dict(case=label, field=k, reference_span=float(np.ptp(y)),
                                       rms=float(np.sqrt(np.mean(diff**2))),
                                       rms_over_span=float(np.sqrt(np.mean(diff**2))/np.ptp(y))))
                # Start an independent continuous solve at the periodic numerical
                # endpoint; this comparison includes one cycle of residual drift.
                init = {k: float(v[k][-1]) for k in NODES}
                init.update({"Q_"+k: float(q[k][-1]) for k in VESSELS})
                times = np.arange(steps+1)*(period/steps)
                ref = independent(times, init, *settings)
                errors = [max(float(np.max(np.abs(a[k]-b[k][1:]))) for k in a)
                          for a, b in zip((v, p, q), ref)]
                reference.append(dict(case=label, volume_error_ml=errors[0],
                                      pressure_error_mmHg=errors[1], flow_error_ml_s=errors[2]))
                print(label, "net AV", net, "mL; daily kJ", daily)
    write(out/"history.csv", history)
    write(out/"daily.csv", match)
    write(out/"shape.csv", shapes)
    write(out/"continuous.csv", reference)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--explore", type=Path, default=ROOT/"explore")
    parser.add_argument("--out", type=Path, default=ROOT/"steady")
    args = parser.parse_args()
    run(args.exe.resolve(), args.out, args.explore)
