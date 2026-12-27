"""Compute calibrated S2/S3 measurements with no external Python dependencies."""
import argparse
import json
import math
from pathlib import Path
import subprocess

from common import (ROOT, S2, S3, UNIT, calibrated, check, integral, read, root_mean_square,
                    write)


def trace(exe, kind, x, y, extra=None):
    args = [exe, kind, "x", "y"]
    if extra:
        args.append(extra)
    text = "x,y\n"+"".join(f"{a},{b}\n" for a, b in zip(x, y))
    run = subprocess.run(args, input=text, stdout=subprocess.PIPE, check=True, text=True)
    result = json.loads(run.stdout)
    check(result["points"] == len(x) == len(y), "incomplete stream")
    return result


def measure_signal(exe, t, y, events=False):
    stats = trace(exe, "signal", t, y, "--allow-repeated" if events else None)
    check(abs(stats["integral"]-integral(t, y)) < 1.e-10 and
          abs(stats["sample_mean"]-math.fsum(y)/len(y)) < 1.e-10, "time quadrature")
    return stats


def tables(base):
    values = read(base/"tables.csv")
    index = {(r["source"], r["case"], r["metric"]): float(r["value"]) for r in values}
    check(len(values) == len(index) == 66, "LP columns")
    comparisons = []
    durations = []
    for case in ("Baseline", "HFpEF"):
        for other in ("S1", "S2"):
            for key in ("LAPmean", "LVPpeak", "LVEDP", "SV", "PP"):
                if (other, case, key) not in index:
                    continue
                paper = index["T1", case, key]
                supp = index[other, case, key]
                comparisons.append(dict(case=case, source=other, metric=key, main=paper,
                                        supplement=supp, difference=supp-paper))
        sv, co = index["S1", case, "SV"], index["S1", case, "CO"]
        durations.append(dict(case=case, co_l_min=co, sv_ml=sv, period_s=.06*sv/co,
                              low_s=.06*(sv-.005)/(co+.005), high_s=.06*(sv+.005)/(co-.005)))
    check(len(comparisons) == 12, "overlapping cells")
    return index, comparisons, durations


def flow(base, exe, case):
    times, q = calibrated(base, "S2A", case)
    length = {"A": 40, "B": 60, "D": 100, "H": 100}[case]
    amp = 14 if case == "H" else 7
    duration = length/100
    check(len(q) == 100 and max(abs(t-i/99) for i, t in enumerate(times)) < 2.e-7, "S2A time")
    theory = []
    for t in times:
        delta = (t-.2+.5) % 1-.5
        theory.append(amp*math.cos(math.pi*delta/duration) if abs(delta)<duration/2 else 0.)
    rms = root_mean_square([u-v for u, v in zip(q, theory)])
    nominal = amp*duration*2/math.pi/.06
    area = measure_signal(exe, times, q)["integral"]/.06
    # Exploratory fit, held separate from the original continuous candidate.
    pulse = [amp*math.sin(math.pi*i/(length-1)) if 0 < i < length-1 else 0. for i in range(100)]
    errors = []
    for shift in range(-50, 50):
        diffs = [v-pulse[(i-shift) % 100] for i, v in enumerate(q)]
        errors.append((root_mean_square(diffs), shift, max(map(abs, diffs))))
    best, shift, maximum = min(errors)
    cycle = measure_signal(exe, [i/100 for i in range(101)], (*q, q[0]))["integral"]/.06
    # The end intervals are nearly, but not exactly, equal after graphic
    # coordinate rounding. Weight by their actual lengths to retain area.
    first, last = times[1]-times[0], times[-1]-times[-2]
    join = (first*q[0]+last*q[-1])/(first+last)
    merged = [join, *q[1:-1], join]
    area_joined = measure_signal(exe, times, merged)["integral"]/.06
    check(abs(area_joined-area)<1.e-10, "seam changed the observed area")
    return dict(case=case, peak_l_min=amp, duration_s=duration, observed_peak=max(q),
                first_peak_s=times[q.index(max(q))], seam_l_min=q[-1]-q[0],
                rms_l_min=rms, nominal_ml=nominal, observed_ml=area, delta_ml=area-nominal,
                shape_within=int(rms <= .15), integral_within=int(abs(area-nominal) <= 1.),
                shift=shift, shifted_rms_l_min=best, shifted_max_l_min=maximum,
                second_rms_l_min=sorted(errors)[1][0], retimed_ml=cycle,
                join_l_min=join, joined_ml=area_joined)


def moving_average(source, width, symmetric):
    prefix = [0.]
    for x in source:
        prefix.append(prefix[-1]+x)
    out = []
    for i in range(len(source)):
        left, right = min(i, width//2), min(len(source)-i-1, (width-1)//2)
        if symmetric:
            left = right = min(left, right)
        out.append((prefix[i+1+right]-prefix[i-left])/(left+right+1))
    return out


def filter_scan(source, plotted):
    check(len(source) == len(plotted), "pressure vertices")
    results = []
    for symmetric in (False, True):
        for width in range(1, 120):
            if symmetric and width % 2 == 0:
                continue
            trial = moving_average(source, width, symmetric)
            errors = [a-b for a, b in zip(trial, plotted)]
            results.append((root_mean_square(errors), max(map(abs, errors)), width,
                            "symmetric" if symmetric else "truncate"))
    best, runner_up = sorted(results)[:2]
    return dict(alternatives=len(results), width=best[2], edges=best[3], rms_mmhg=best[0],
                max_mmhg=best[1], next_width=runner_up[2], next_edges=runner_up[3],
                next_rms_mmhg=runner_up[0])

def pv(base, exe, panel, case):
    volume, pressure = calibrated(base, panel, case)
    dv = volume[-1]-volume[0]
    dp = pressure[-1]-pressure[0]
    suspicious = (panel, case) == ("S3A", "LV")
    chord = .5*(pressure[0]+pressure[-1])*dv*UNIT
    open_work = -integral(volume, pressure)*UNIT
    closed = abs(dv) <= 1. and abs(dp) <= 1. and not suspicious
    reason = "last_segment" if suspicious else ("within" if closed else "gap")
    info = trace(exe, "pv", pressure, volume, "--chord" if closed else None)
    reverse = trace(exe, "pv", pressure[::-1], volume[::-1], "--chord" if closed else None)
    observed = info["path_work_j"]
    err = max(abs(observed-open_work), abs(reverse["path_work_j"]+observed))
    before_last = -integral(volume[:-1], pressure[:-1])*UNIT
    loop = ""
    if closed:
        # Signed shoelace area is independent of the anchored summation
        # used for the streaming pressure-volume API.
        loop = .5*UNIT*math.fsum(v*q-w*p for v, w, p, q in
                                 zip(volume, volume[1:]+volume[:1], pressure, pressure[1:]+pressure[:1]))
        err = max(err, abs(info["closure_correction_j"]-chord), abs(loop-info["loop_work_j"]),
                  abs(loop-open_work-chord), abs(loop+reverse["loop_work_j"]))
    else:
        check("loop_work_j" not in info and "loop_work_j" not in reverse, "unqualified closure")
    check(err <= 1.e-9, f"PV accumulation mismatch {panel} {case}")
    return dict(panel=panel, case=case, points=len(volume), dv_ml=dv, dp_mmhg=dp,
                span_ml=max(volume)-min(volume), peak_mmhg=max(pressure), path_j=observed,
                chord_j=chord, status=reason, loop_j=loop, comparison_j=err,
                last_dv_ml=volume[-1]-volume[-2], last_dp_mmhg=pressure[-1]-pressure[-2],
                path_without_last_j=before_last, gap_without_last_mmhg=pressure[-2]-pressure[0],
                gap_without_last_ml=volume[-2]-volume[0])


def paired(base, exe, name, tab):
    t, p = calibrated(base, "S2B", name)
    tc, aorta = calibrated(base, "S2C", name)
    _, atrial = calibrated(base, "S2D", name)
    v, plotted = calibrated(base, "S2E", name)
    check(len(t) == len(tc) == len(atrial) == len(v), "point count")
    dt = max(abs(a-b) for a, b in zip(t, tc))
    check(dt < 3.e-7, "time pairing")
    stats = measure_signal(exe, t, atrial, True)
    alternate = measure_signal(exe, tc, atrial, True)
    raw = [a-b for a, b in zip(p, plotted)]
    # S2D has no clock. These two time estimates are conditional on
    # ordering and do not identify an unsmoothed pressure signal.
    target = tab["S2", name, "LAPmean"]
    averaging = dict(case=name, points=len(t), equal_intervals=stats["repeated_intervals"],
                     max_time_delta_s=dt, printed_lap_mmhg=target, vertex_mmhg=stats["sample_mean"],
                     estimated_time_mmhg=stats["time_mean"], alternative_mmhg=alternate["time_mean"],
                     vertex_delta_mmhg=stats["sample_mean"]-target,
                     estimated_delta_mmhg=stats["time_mean"]-target)
    smoothing = dict(case=name, raw_max_mmhg=max(map(abs, raw)), raw_rms_mmhg=root_mean_square(raw),
                     raw_peak_delta_mmhg=max(p)-max(plotted),
                     work_difference_j=-UNIT*integral(v, raw), **filter_scan(p, plotted))
    return (averaging, smoothing,
            (("S2B", "LVPpeak", max(p)), ("S2C", "PP", max(aorta)-min(aorta)),
             ("S2E", "SV", max(v)-min(v)), ("S2E", "LVPpeak", max(plotted))))

def generate(base, exe, out):
    out.mkdir(exist_ok=True, parents=True)
    index, overlap, periods = tables(base)
    waves = [flow(base, exe, k) for k in S2[:-1]]
    paths = [pv(base, exe, panel, key) for panel in ("S2D", "S2E", "S3A", "S3B")
             for key in (S2 if panel.startswith("S2") else S3)]
    measures, averages, filters, bars = [], [], [], []

    def compare(source, panel, key, metric, measurement):
        reference = index[source, key, metric]
        error = measurement-reference
        measures.append(dict(source=source, panel=panel, case=key, metric=metric,
                             unit="mL" if metric == "SV" else "mmHg", published=reference,
                             figure=measurement, difference=error, within=int(abs(error) <= 1.)))

    for key in S2:
        means, smoothing, readings = paired(base, exe, key, index)
        averages.append(means)
        filters.append(smoothing)
        for panel, metric, value in readings:
            compare("S2", panel, key, metric, value)

    frame, = [f for f in read(base/"axes.csv") if f["panel"] == "S3C"]
    for row in read(base/"bars.csv"):
        value = (float(frame["bottom"])-float(row["y"]))*40./float(frame["height"])
        bars.append(dict(case=row["case"], pressure_mmHg=value))
        if row["case"] == "co":
            compare("T1", "S3C", "pulsatile", "PP", value)
    v, p = calibrated(base, "S3A", "co")
    compare("T1", "S3A", "pulsatile", "SV", max(v)-min(v))
    compare("T1", "S3A", "pulsatile", "LVPpeak", max(p))

    for dest, rows in (("overlap", overlap), ("periods", periods), ("waves", waves),
                       ("paths", paths), ("measurements", measures), ("averages", averages),
                       ("filters", filters), ("bars", bars)):
        write(out/(dest+".csv"), rows)
    print(len(overlap), "LP overlaps,", len(measures), "figure-to-table checks,",
          len(paths), "ordered paths,", sum(row["loop_j"] != "" for row in paths), "closures")
    print("Original half-sine hypothesis:",
          sum(r["shape_within"] and r["integral_within"] for r in waves), "of 4 within both limits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT/"source")
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    generate(args.source, args.trace.resolve(), args.out)
