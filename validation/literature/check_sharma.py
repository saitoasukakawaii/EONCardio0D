#!/usr/bin/env python3
"""Check the healthy sharma.csv against an independent pressure-state RK4.

Sharma et al. (2026), supplement Eqs. 1–38 and Tables 2–7,
doi:10.3389/fbioe.2026.1841734.s001. RR = 1 s, Kv,ao = 7.
Use the unmodified sharma.json (30 beats, 20,000 steps/beat).
This checks implementation agreement at a common step, not biological accuracy.
"""

import argparse
import csv
from math import copysign, cos, isfinite, pi, sin, sqrt

BEATS, STEPS = 30, 20_000
STOP = 5 * pi / 12
AREA_SCALE = 1 / (1 - cos(STOP))**2
NODES = "LA LV RA RV AO SA SV PA PAT PV".split()
VALVES = "MV AV TV PValve".split()
FLOWS = VALVES + NODES[4:]
COLUMNS = ([p + n for p in ("P_", "V_") for n in NODES] +
           ["Q_" + n for n in FLOWS] +
           [p + n for n in VALVES for p in ("Theta_rad_", "Omega_rad_s_")] +
           ["Mean_Q_" + n for n in FLOWS])


def valve(dp, angle, speed, cq, kv):
    c = cos(angle)
    q = cq * (1 - c)**2 * AREA_SCALE * copysign(sqrt(abs(dp)), dp)
    acc = (5500 * dp + 2 * q) * c - 50 * speed
    if q > 0:
        acc -= kv * q * sin(2 * angle)
    if ((angle <= 0 and speed <= 0 and acc <= 0) or
            (angle >= STOP and speed >= 0 and acc >= 0)):
        return q, 0, 0
    return q, speed, acc


def rhs(t, y):
    (vla, vlv, vra, vrv, psas, qsas, psat, qsat, psvn, ppas, qpas, ppat,
     qpat, ppvn, tm, wm, ta, wa, tt, wt, tp, wp) = y
    ea = 0 if t < .875 else .5 * (1 - cos((t - .875) * 2 * pi / .125))
    if t < .3:
        ev = .5 * (1 - cos(t * pi / .3))
    elif t < .45:
        ev = .5 * (1 + cos((t - .3) * pi / .15))
    else:
        ev = 0
    pla = 1 + (.15 + .1 * ea) * (vla - 4)
    pra = 1 + (.15 + .1 * ea) * (vra - 4)
    plv = 1 + (.07 + 2.43 * ev) * (vlv - 5)
    prv = 1 + (.07 + 1.08 * ev) * (vrv - 10)
    qmi, dtm, dwm = valve(pla - plv, tm, wm, 400, 3.5)
    qao, dta, dwa = valve(plv - psas, ta, wa, 350, 7)
    qti, dtt, dwt = valve(pra - prv, tt, wt, 400, 3.5)
    qpo, dtp, dwp = valve(prv - ppas, tp, wp, 350, 7)
    qsvn = (psvn - pra) / .075
    qpvn = (ppvn - pla) / .006
    dy = (qpvn - qmi, qmi - qao, qsvn - qti, qti - qpo,
          (qao - qsas) / .08, (psas - psat - .003 * qsas) / .000062,
          (qsas - qsat) / 1.6, (psat - psvn - 1.07 * qsat) / .0017,
          (qsat - qsvn) / 20.5,
          (qpo - qpas) / .18, (ppas - ppat - .002 * qpas) / .000052,
          (qpas - qpat) / 3.8, (ppat - ppvn - .13 * qpat) / .0017,
          (qpat - qpvn) / 20.5, dtm, dwm, dta, dwa, dtt, dwt, dtp, dwp)
    q = (qmi, qao, qti, qpo, qsas, qsat, qsvn, qpas, qpat, qpvn)
    p = (pla, plv, pra, prv, psas, psat, psvn, ppas, ppat, ppvn)
    return dy, q, p


def shift(y, h, k):
    return [a + h * b for a, b in zip(y, k)]


def reference():
    y = [60, 130, 39, 110, 100, 0, 100, 0, 10, 20, 0, 20, 0, 10] + [0] * 8
    h = 1 / STEPS
    for beat in range(BEATS):
        for i in range(STEPS):
            t = i * h
            a, qa, _ = rhs(t, y)
            b, qb, _ = rhs(t + h/2, shift(y, h/2, a))
            c, qc, _ = rhs(t + h/2, shift(y, h/2, b))
            d, qd, _ = rhs(t + h, shift(y, h, c))
            y = [z + h/6 * (u + 2*v + 2*w + x)
                 for z, u, v, w, x in zip(y, a, b, c, d)]
            # Inelastic contact at the end of an accepted step.
            for j in (14, 16, 18, 20):
                if y[j] <= 0:
                    y[j], y[j+1] = 0, max(0, y[j+1])
                elif y[j] >= STOP:
                    y[j], y[j+1] = STOP, min(0, y[j+1])
            if beat == BEATS - 1:
                _, q, p = rhs((i + 1) * h, y)
                v = tuple(y[:4]) + tuple(z * r for z, r in zip(
                    p[4:], (.08, 1.6, 20.5, .18, 3.8, 20.5)))
                mean_q = tuple((u + 2*v1 + 2*w + x) / 6
                               for u, v1, w, x in zip(qa, qb, qc, qd))
                yield p + v + q + tuple(y[14:]) + mean_q


def check(stream):
    rows = csv.DictReader(stream)
    if sorted(rows.fieldnames or []) != sorted(["phase_s"] + COLUMNS):
        raise ValueError("Expected all columns of the healthy sharma.csv")
    diff = dict.fromkeys(COLUMNS, 0.0)
    norm = diff.copy()
    for i, ref in enumerate(reference(), 1):
        row = next(rows, None)
        if row is None or None in row or not abs(float(row["phase_s"]) - i/STEPS) < 1e-12:
            raise ValueError(f"Missing or misaligned sample {i}")
        for key, value in zip(COLUMNS, ref):
            x = float(row[key])
            if not (isfinite(x) and isfinite(value)):
                raise ValueError(f"Nonfinite {key} at sample {i}")
            diff[key] += (x - value)**2
            norm[key] += value**2
    if next(rows, None) is not None:
        raise ValueError("Extra samples in sharma.csv")
    errors = {k: sqrt(diff[k] / norm[k]) for k in COLUMNS}
    for name, error in errors.items():
        print(f"{name:24s} {error:.6e}")
    worst = max(errors, key=errors.get)
    print(f"{STEPS} samples, {len(errors)} signals, max relative L2 "
          f"{errors[worst]:.6e} ({worst})")
    return int(errors[worst] > 1e-8)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", help="native output, e.g. results/sharma.csv")
    with open(parser.parse_args().csv_path, newline="", encoding="utf-8") as src:
        raise SystemExit(check(src))
