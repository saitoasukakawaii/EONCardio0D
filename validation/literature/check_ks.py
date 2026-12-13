#!/usr/bin/env python3
"""Check beat 11 of both Korakianitis & Shi (Med Eng Phys, 2006) cases.

Usage: python3 check_ks.py results/ks_simple.csv results/ks_full.csv

Uses only Python's standard library. This independent formulation integrates
vascular pressures and flow-balanced chamber volumes. The physical chamber
volumes include the diaphragm displacement when computing pressure and output.
It intentionally shares the case assumptions and time step with EON. Agreement
checks implementation consistency, not agreement with the paper's figures.
"""

import argparse
import csv
from math import copysign, cos, isfinite, pi, sqrt
from pathlib import Path

N = 10_000
DT = 1.0 / N
STOP = 75 * pi / 180
AREA_SCALE = (1 - cos(STOP)) ** 2
# LV, LA, systemic sinus/artery/vein pressures, sinus/artery flows, then
# RV, RA and the corresponding pulmonary variables. Initial conditions from
# Sharma et al., supplementary Table 2, since K&S do not give a full state.
INITIAL = (130., 60., 100., 100., 10., 0., 0., 110., 39., 20., 20., 10., 0., 0.)
FIELDS = ("P_LV", "P_AO", "P_RV", "P_PA", "V_LV", "V_RV",
          "Q_AV", "Q_MV", "Q_PValve", "Q_TV")


def rhs(t, state, full, output=False):
    lv, la, sas, sat, svn, qs, qt, rv, ra, pas, pat, pvn, ps, pt = state[:14]
    if full:
        # Eqs. 11-12, apply +/- area * displacement (m^3 to mL) exactly once.
        x, u, z, w = state[22:]
        lv += 470 * x
        la -= 470 * x
        rv += 470 * z
        ra -= 470 * z

    # Eqs. 2-6. The 90 ms atrial pulse crosses the period boundary.
    phase = t % 1.0
    if phase < 0.30:
        ev = (1 - cos(pi * phase / 0.30)) / 2
    elif phase < 0.45:
        ev = (1 + cos(pi * (phase - 0.30) / 0.15)) / 2
    else:
        ev = 0.0
    elapsed = (phase - 0.92) % 1.0
    ea = 0.15
    if full and elapsed < 0.09:
        ea += 0.05 * (1 - cos(2 * pi * elapsed / 0.09))
    el, er = 0.10 + 2.40 * ev, 0.10 + 1.05 * ev
    plv, pla = 1 + el * (lv - 5), 1 + ea * (la - 4)
    prv, pra = 1 + er * (rv - 10), 1 + ea * (ra - 4)

    # Eqs. 13-17. Use signed reverse flow for an incompletely closed leaflet.
    flows, rates = [], []
    for j, (dp, cq) in enumerate(((plv - sas, 350), (pla - plv, 400),
                                  (prv - pas, 350), (pra - prv, 400))):
        if not full:
            flows.append(cq * sqrt(max(dp, 0.0)))
            continue
        angle, speed = state[14 + 2*j:16 + 2*j]
        area = (1 - cos(angle)) ** 2 / AREA_SCALE
        flows.append(cq * area * copysign(sqrt(abs(dp)), dp))
        accel = 5500 * dp * cos(angle) - 50 * speed
        if ((angle <= 0 and speed <= 0 and accel <= 0) or
                (angle >= STOP and speed >= 0 and accel >= 0)):
            rates.extend((0.0, 0.0))
        else:
            rates.extend((speed, accel))
    av, mv, pv, tv = flows
    if output:
        values = (plv, sas, prv, pas, lv, rv, av, mv, pv, tv)
        return values + (x, z) if full else values

    # Eqs. 18-23. Eq. 21 uses the arterial pressure consistent with Fig. 5.
    qsvn, qpvn = (svn - pra) / 0.075, (pvn - pla) / 0.006
    d = [mv - av, qpvn - mv, (av - qs) / 0.08, (qs - qt) / 1.6,
         (qt - qsvn) / 20.5, (sas - sat - 0.003 * qs) / 0.000062,
         (sat - svn - (0.05 + 0.50 + 0.52) * qt) / 0.0017,
         tv - pv, qsvn - tv, (pv - ps) / 0.18, (ps - pt) / 3.8,
         (pt - qpvn) / 20.5, (pas - pat - 0.002 * ps) / 0.000052,
         (pat - pvn - (0.01 + 0.05 + 0.25) * pt) / 0.0017]
    if full:
        d.extend(rates)
        # Eq. 10 and Table 3. Convert the pressure difference to Pa.
        for pos, vel, elastance, dp in ((x, u, el, plv - pla), (z, w, er, prv - pra)):
            force = 2.5 * ea - 20 * elastance + dp * 133.322 * 0.00047
            d.extend((vel, (force - 0.0004 * vel - 9000 * pos) / 0.0004))
    return d


def reference(full):
    y = list(INITIAL) + [0.0] * (12 if full else 0)
    for i in range(11 * N):
        t = i * DT
        a = rhs(t, y, full)
        b = rhs(t + DT / 2, [v + DT / 2 * k for v, k in zip(y, a)], full)
        c = rhs(t + DT / 2, [v + DT / 2 * k for v, k in zip(y, b)], full)
        d = rhs(t + DT, [v + DT * k for v, k in zip(y, c)], full)
        y = [v + DT / 6 * (p + 2*q + 2*r + s) for v, p, q, r, s in zip(y, a, b, c, d)]
        if full:
            for j in (14, 16, 18, 20):
                if y[j] <= 0:
                    y[j], y[j+1] = 0.0, max(y[j+1], 0.0)
                elif y[j] >= STOP:
                    y[j], y[j+1] = STOP, min(y[j+1], 0.0)
        if i >= 10 * N:
            yield rhs((i + 1) * DT, y, full, output=True)


def check(path, full):
    fields = FIELDS + (("KG_m_Left", "KG_m_Right") if full else ())
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if not set(("phase_s",) + fields).issubset(reader.fieldnames or ()):
            raise ValueError(f"{path} lacks required waveform columns")
        rows = []
        for i, row in enumerate(reader, 1):
            phase = float(row["phase_s"])
            if not isfinite(phase) or abs(phase - i * DT) > 1e-12:
                raise ValueError(f"{path} has an unexpected phase at sample {i}")
            rows.append(tuple(float(row[name]) for name in fields))
        if len(rows) != N:
            raise ValueError(f"{path} has {len(rows)} samples, expected {N}")

    print(f"{path}   field   max_abs_error   relative_L2   limit")
    passed = True
    for field, actual, ref in zip(fields, zip(*rows), zip(*reference(full))):
        delta = [abs(a - b) for a, b in zip(actual, ref)]
        rel = sqrt(sum(e * e for e in delta) / sum(b * b for b in ref))
        # The square root at valve opening amplifies small pressure differences.
        limit = 0.005 if field.startswith("Q_") else 0.0001
        ok = isfinite(rel) and rel <= limit
        print(f"{field:>12} {max(delta):14.6g} {rel:13.6g} {limit:8g}  {'PASS' if ok else 'FAIL'}")
        passed &= ok
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simple", type=Path)
    parser.add_argument("full", type=Path)
    args = parser.parse_args()
    try:
        simple = check(args.simple, False)
        full = check(args.full, True)
    except (OSError, TypeError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    return 0 if simple and full else 1


if __name__ == "__main__":
    raise SystemExit(main())
