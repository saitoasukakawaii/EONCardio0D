"""Continuous pressure-time offset audit at fixed volume phases (one-second beats)."""
import argparse
import csv
import sys

from pv_bounds import axis, bracket, compare, finite, inputs, series


def bounds_at(pressure, rows, shift):
    # Reuse the linear, zero-offset V0 bounds. Both ends move by -deltaP/E.
    lower, upper = [], []
    for r in rows:
        t = r["t_s"] + shift
        delta = (bracket(pressure, t)[1] - r["pressure_mmhg"]) / r["elastance"]
        lower.append(r["lo_ml"] - delta)
        upper.append(r["hi_ml"] - delta)
    return lower, upper


def intersect(left, right, v0):
    """Clip [0,1] against affine constraints on one interpolation segment."""
    lo, hi = 0., 1.
    lows = list(zip(left[0], right[0]))
    highs = list(zip(left[1], right[1]))
    if v0 is not None:
        lows.append((v0, v0))
        highs.append((v0, v0))
    for a, b in lows:
        for c, d in highs:
            start, end = a-c, b-d
            if start > 0 and end > 0:
                return None
            if start > 0:
                lo = max(lo, start/(start-end))
            elif end > 0:
                hi = min(hi, start/(start-end))
            if lo > hi:
                return None
    return lo, hi


def intervals(pressure, rows, width, v0):
    if not rows or finite(width) < 0:
        raise ValueError("expected samples and nonnegative half-width")
    knots = {-width, width}
    for r in rows:
        t = r["t_s"]
        if t-width < pressure[0][0] or t+width > pressure[0][-1]:
            raise ValueError("incomplete pressure coverage")
        knots.update(p-t for p in pressure[0] if -width < p-t < width)
    result = []
    a = -width
    left = bounds_at(pressure, rows, a)
    for b in sorted(knots)[1:] or [width]:
        right = bounds_at(pressure, rows, b)
        span = intersect(left, right, v0)
        if span is not None:
            start = a if span[0] == 0 else a+(b-a)*span[0]
            end = b if span[1] == 1 else a+(b-a)*span[1]
            if result and start <= result[-1][1]:
                result[-1] = (result[-1][0], max(result[-1][1], end))
            else:
                result.append((start, end))
        a, left = b, right
    return result


def run(window_ms=20., dp=1., dv=2.):
    width = finite(window_ms)/1000
    for name, _, obs, cfg, kg in inputs():
        pressure = series(axis(obs["P_LV"]))
        rows, v0 = compare(obs, cfg, kg, "linear", dp, dv)
        common = [r for r in rows if pressure[0][0] <= r["t_s"]-width
                  and r["t_s"]+width <= pressure[0][-1]]
        if len(common) < 2:
            raise ValueError("too few common samples")
        for policy, ref in (("fixed", v0), ("free", None)):
            spans = intervals(pressure, common, width, ref)
            for lo, hi in spans or [(None, None)]:
                yield dict(model=name, policy=policy, window_ms=window_ms,
                           dp_mmhg=dp, dv_ml=dv, total=len(rows), retained=len(common),
                           zero_ok=any(a <= 0 <= b for a, b in spans),
                           intervals=len(spans), min_ms="" if lo is None else lo*1000,
                           max_ms="" if hi is None else hi*1000)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window-ms", type=float, default=20.)
    parser.add_argument("--dp", type=float, default=1.)
    parser.add_argument("--dv", type=float, default=2.)
    try:
        data = list(run(**vars(parser.parse_args())))
    except ValueError as exc:
        parser.error(str(exc))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
