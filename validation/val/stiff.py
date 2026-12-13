#!/usr/bin/env python3
"""VAL-06. Restart independent stiff ODEs from the first saved sample of a beat."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import scipy
from scipy.integrate import solve_ivp

ROOT = Path(__file__).resolve().parents[2]
NODES = "LA LV RA RV AO SA SV PA PAT PV".split()
VALVES = "MV AV TV PValve".split()
INERTIAL = "AO SA PA PAT".split()
C = (.08, 1.6, 20.5, .18, 3.8, 20.5)
STOP = math.radians(75)
RTOL, ATOL, HMAX = 1e-7, 1e-9, .001


def read_beat(waves, case):
    report = json.loads((waves / (case + ".json")).read_text())
    with (waves / (case + ".csv")).open() as f:
        keys = f.readline().strip().split(",")
        data = np.loadtxt(f, delimiter=",", unpack=True)
    n = 20000 if case == "sharma" else 10000
    if data.shape != (len(keys), n) or not np.isfinite(data).all():
        raise ValueError(f"{case}: incomplete or nonfinite data")
    signals = dict(zip(keys, data))
    t = signals["phase_s"]
    if (report["cycles"] != (30 if case == "sharma" else 11)
            or not math.isclose(report["dt_s"], 1 / n)
            or not np.allclose(t, np.arange(1, n + 1) / n, atol=1e-12, rtol=0)):
        raise ValueError(f"{case}: expected the published example's beat and grid")
    return report, signals


def hemodynamics(t, y, dynamic, av_vortex=7., atrial_start=.875, lv_zero=5.):
    # Chamber volumes, vascular pressures and four arterial flows are states.
    la, lv, ra, rv, ao, sa, sv, pa, pat, pv, qa, qs, qp, qt = y[:14]
    ev = (.5 * (1 - math.cos(math.pi*t/.30)) if t < .30 else
          .5 * (1 + math.cos(math.pi*(t-.30)/.15)) if t < .45 else 0.)
    ea = .5*(1-math.cos(2*math.pi*(t-atrial_start)/(1-atrial_start))) if dynamic and t >= atrial_start else 0.
    e0 = .07 if dynamic else .10
    pla = 1 + (.15+.10*ea)*(la-4)
    pra = 1 + (.15+.10*ea)*(ra-4)
    plv = 1 + (e0+(2.50-e0)*ev)*(lv-lv_zero)
    prv = 1 + (e0+(1.15-e0)*ev)*(rv-10)
    dp = (pla-plv, plv-ao, pra-prv, prv-pa)
    valves, torque = [], []
    for i, delta in enumerate(dp):
        cq = 400 if i % 2 == 0 else 350
        if dynamic:
            theta, speed = y[14+i], y[18+i]
            # Equivalent area law expressed using half angles.
            area = (math.sin(theta/2) / math.sin(STOP/2))**4
            q = cq * area * math.copysign(math.sqrt(abs(delta)), delta)
            kv = 3.5 if i % 2 == 0 else (av_vortex if i == 1 else 7.)
            torque.append((5500*delta+2*q)*math.cos(theta)
                          - 50*speed - kv*max(q, 0.)*math.sin(2*theta))
        else:
            q = cq * math.sqrt(max(delta, 0.))
        valves.append(q)
    pressures = (pla, plv, pra, prv, ao, sa, sv, pa, pat, pv)
    flows = (*valves, qa, qs, (sv-pra)/.075, qp, qt, (pv-pla)/.006)
    return pressures, flows, torque


def guards(mode, av_vortex=7., atrial_start=.875, lv_zero=5.):
    # mode -1 and +1 mean held at the lower and upper stop, 0 means free.
    # With positive inward gaps, every event is a descending zero crossing.
    events, changes = [], []
    for i, side in enumerate(mode):
        if side:
            def release(t, y, i=i, side=side):
                return side * hemodynamics(t, y, True, av_vortex, atrial_start, lv_zero)[2][i]
            events.append(release)
            changes.append((i, 0))
        else:
            for bound in (-1, 1):
                def contact(t, y, i=i, bound=bound):
                    gap = y[14+i] if bound == -1 else STOP-y[14+i]
                    # BDF's first steps after release can have an inward
                    # velocity but a displacement below floating-point precision.
                    # Count impacts only on approach to the stop.
                    if abs(gap) <= 1e-14 and bound*y[18+i] <= 0:
                        return 1e-14
                    return gap
                events.append(contact)
                changes.append((i, bound))
    for event in events:
        event.terminal, event.direction = True, -1
    return events, changes


def integrate(wave, dynamic, method, *, av_vortex=7., atrial_start=.875, lv_zero=5.):
    if not 0 <= atrial_start < 1:
        raise ValueError("Invalid fractional onset")
    t = wave["phase_s"]
    state_names = (["V_"+n for n in NODES[:4]] + ["P_"+n for n in NODES[4:]]
                   + ["Q_"+n for n in INERTIAL])
    if dynamic:
        state_names += [p+n for p in ("Theta_rad_", "Omega_rad_s_") for n in VALVES]
    # The final state integrates AV flow directly on [dt,T].
    y = np.array([wave[k][0] for k in state_names] + [0.])
    mode, events_log = [], []
    if dynamic:
        torque = hemodynamics(t[0], y, True, av_vortex, atrial_start, lv_zero)[2]
        for i, acceleration in enumerate(torque):
            theta, speed = y[14+i], y[18+i]
            mode.append(-1 if theta == 0 and speed == 0 and acceleration <= 0 else
                        1 if theta == STOP and speed == 0 and acceleration >= 0 else 0)

    def rhs(time, state):
        p, q, torque = hemodynamics(time, state, dynamic, av_vortex, atrial_start, lv_zero)
        mv, av, tv, pulmonic, qa, qs, qsv, qp, qt, qpv = q
        ao, sa, sv, pa, pat, pv = p[4:]
        return [qpv-mv, mv-av, qsv-tv, tv-pulmonic,
                (av-qa)/C[0], (qa-qs)/C[1], (qs-qsv)/C[2],
                (pulmonic-qp)/C[3], (qp-qt)/C[4], (qt-qpv)/C[5],
                (ao-sa-.003*qa)/.000062, (sa-sv-1.07*qs)/.0017,
                (pa-pat-.002*qp)/.000052, (pat-pv-(.13 if dynamic else .31)*qt)/.0017,
                *(0. if side else state[18+i] for i, side in enumerate(mode)),
                *(0. if side else torque[i] for i, side in enumerate(mode)), av]

    z = np.empty((len(y), len(t)))
    start, pos, nfev = t[0], 0, 0
    while start < t[-1]:
        events, changes = guards(mode, av_vortex, atrial_start, lv_zero)
        sol = solve_ivp(rhs, (start, t[-1]), y, method=method, max_step=HMAX,
                        rtol=RTOL, atol=ATOL, events=events or None, dense_output=True)
        if not sol.success:
            raise RuntimeError(f"{method} at {sol.t[-1]}: {sol.message}")
        nfev += sol.nfev
        end = sol.t[-1]
        if end <= start or len(events_log) > 256:
            raise RuntimeError(f"{method}: stalled contact sequence at {start}")
        last = np.searchsorted(t, end, side="right")
        if last > pos:
            z[:, pos:last] = sol.sol(t[pos:last])
        pos, start, y = last, end, sol.y[:, -1].copy()
        if sol.status == 1:
            k = next(k for k, times in enumerate(sol.t_events) if len(times))
            i, side = changes[k]
            events_log.append([VALVES[i], {-1: "closed", 1: "open", 0: "release"}[side],
                               float(end)])
            mode[i] = side
            if side:
                y[14+i], y[18+i] = (STOP if side == 1 else 0.), 0.
                # Inertia can drive a leaflet into a stop after its torque has
                # reversed. Evaluate the torque with the *post-impact* speed.
                if side * hemodynamics(end, y, True, av_vortex, atrial_start, lv_zero)[2][i] < 0:
                    mode[i] = 0
                    events_log.append([VALVES[i], "release", float(end)])
            if pos and t[pos-1] == end:
                z[:, pos-1] = y
    if pos != len(t) or not np.isfinite(z).all():
        raise ValueError("Incomplete reference trajectory")
    if dynamic and (z[14:18].min() < -1e-8 or z[14:18].max() > STOP+1e-8):
        raise ValueError("Undetected leaflet impact")
    p, q, _ = zip(*(hemodynamics(x, state, dynamic, av_vortex, atrial_start, lv_zero) for x, state in zip(t, z.T)))
    signals = dict(zip(state_names, z[:-1]))
    signals.update(zip(("P_"+n for n in NODES), np.asarray(p).T))
    signals.update(zip(("Q_"+n for n in VALVES+NODES[4:]), np.asarray(q).T))
    for i, c in enumerate(C):
        signals["V_"+NODES[i+4]] = c*z[4+i]
    total = sum(signals["V_"+n] for n in NODES)
    return signals, dict(nfev=nfev, events=events_log, net_AV_mL=float(z[-1,-1]),
                         volume_drift_mL=float(np.max(np.abs(total-total[0]))))


def errors(test, ref, t):
    result = {}
    for key, y in ref.items():
        # Exclude the first point imposed as a common initial condition.
        diff = test[key][1:] - y[1:]
        k = np.argmax(abs(diff))
        rmse, span = np.sqrt(np.mean(diff**2)), np.ptp(y[1:])
        result[key] = dict(rmse=float(rmse), max_abs=float(abs(diff[k])),
                           t_max_s=float(t[1+k]),
                           nrmse_pct=float(100*rmse/span) if span else None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--waves", type=Path, default=ROOT/"results/literature/waves")
    parser.add_argument("--out", type=Path, default=ROOT/"results/val")
    args = parser.parse_args()
    results = dict(scipy=scipy.__version__, numpy=np.__version__, rtol=RTOL,
                   atol=ATOL, max_step_s=HMAX, cases={})
    for case in ("ks_simple", "sharma"):
        report, wave = read_beat(args.waves, case)
        t = wave["phase_s"]
        radau, rs = integrate(wave, case == "sharma", "Radau")
        bdf, bs = integrate(wave, case == "sharma", "BDF")
        net = report["dt_s"] * math.fsum(wave["Mean_Q_AV"][1:])
        results["cases"][case] = dict(
            beat=report["cycles"], periodic=report["converged"],
            start_s=float(t[0]), end_s=float(t[-1]), samples=len(t)-1,
            eon_net_AV_mL=net, Radau=rs, BDF=bs,
            eon_vs_radau=errors(wave, radau, t), eon_vs_bdf=errors(wave, bdf, t),
            bdf_vs_radau=errors(bdf, radau, t))
        print(f"{case} AV [dt,T] mL   EON {net:.7f}   Radau {rs['net_AV_mL']:.7f}"
              f"   BDF {bs['net_AV_mL']:.7f}")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out/"stiff.json").write_text(json.dumps(results, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
