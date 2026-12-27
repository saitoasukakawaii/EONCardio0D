"""Confront published curves and markers with fixed (never fitted here) inputs."""
import argparse
from collections import defaultdict
from decimal import Decimal
import math
from pathlib import Path
from statistics import fmean

from common import CHANNELS, read, series, write
from tables import HERE, columns, require

TOL = dict(pa=1., hr=1., co=.05)
METHODS = ("nominal", "no_refill", "rounded", "log10")


def curves(s, p, key, mode, data, rows):
    style = "dashed" if mode == "no_refill" else "solid"
    groups = defaultdict(list)
    tol = TOL[key]
    for row in rows:
        if int(row["subject"]) != s or not row[style]:
            continue
        t = int(row["minute"])
        value, lo, hi = (float(row[style+suffix]) for suffix in ("", "_low", "_high"))
        require(lo <= value <= hi, "vector envelope")
        model = data[key][t]
        error = model-value
        possible = lo-tol <= model <= hi+tol
        certain = max(abs(model-lo), abs(model-hi)) <= tol
        sample = (t, error, possible, certain)
        phase = "before" if t < p["start"] else ("during" if t < p["stop"] else "after")
        groups["all"].append(sample)
        groups[phase].append(sample)
    for label, samples in groups.items():
        count = len(samples)
        passed = sum(abs(d) <= tol for _, d, _, _ in samples)
        peak, err, _, _ = max(samples, key=lambda v: abs(v[1]))
        yield dict(subject=s, channel=key, mode=mode, style=style, phase=label, n=count,
                   hit=passed, certain=sum(v[3] for v in samples), possible=sum(v[2] for v in samples),
                   consistent=int(passed*10 >= 9*count), bias=fmean(v[1] for v in samples),
                   rmse=math.sqrt(fmean(v[1]**2 for v in samples)), max_abs=abs(err), peak_min=peak)


def bounds(p, t):
    # Comparison principle: the autonomic input S(Pa) stays between 0 and 1.
    factor = math.exp(-math.tau*p["cut"]*t)
    delta = (p["hr_max"]-p["hr_min"])*factor/2
    return p["hr_min"]+delta, p["hr_max"]-delta


def bound_test(s, p, data, rows):
    col = columns()[s-1]
    widths = {k: .5*10**Decimal(col[k]).as_tuple().exponent
              for k in ("hr_min", "hr_max", "cut")}
    count, below, above, robust, rounded = 0, 0, 0, 0, 0
    margin, peak, first = -math.inf, 0, None
    for row in rows:
        if int(row["subject"]) != s or not row["solid"]:
            continue
        t = int(row["minute"])
        x, a, b = (float(row["solid"+suffix]) for suffix in ("", "_low", "_high"))
        lo, hi = bounds(p, t)
        require(lo-1e-9 <= data["hr"][t] <= hi+1e-9, "model violates effector envelope")
        count += 1
        above += int(x > hi)
        below += int(x < lo)
        distance = max(a-hi, lo-b)
        if distance > margin:
            margin, peak = distance, t
        if distance > 0:
            robust += 1
            if first is None:
                first = t
        # Directed widening by half a unit in the last printed place for
        # both frequencies, including HR_min=0 (allow a nonnegative range).
        fastest = p["cut"]+widths["cut"]
        wide_lo = bounds(dict(p, cut=fastest, hr_min=max(0, p["hr_min"]-widths["hr_min"]),
                              hr_max=p["hr_max"]-widths["hr_max"]), t)[0]
        wide_hi = bounds(dict(p, cut=fastest, hr_min=p["hr_min"]+widths["hr_min"],
                              hr_max=p["hr_max"]+widths["hr_max"]), t)[1]
        rounded += int(b < wide_lo or a > wide_hi)
    return dict(subject=s, n=count, above=above, below=below, outside_pt=robust,
                outside_pt_and_round=rounded, first_outside_pt=first, margin=margin, peak_min=peak,
                upper_500=bounds(p, 500)[1], model_500=data["hr"][-1],
                figure_500=next(float(r["solid"]) for r in rows if int(r["subject"]) == s
                                and r["minute"] == "500"))


def interp(data, key, t):
    y = data[key]
    require(0 <= t <= 500, "would extrapolate")
    j = t*((len(y)-1)//500)
    i = int(j)
    return y[i] if j == i else y[i]+(j-i)*(y[i+1]-y[i])


def range_over(data, key, t, dt):
    lo, hi = max(t-dt, 0), min(t+dt, 500)
    per = (len(data[key])-1)//500
    window = data[key][math.ceil(lo*per):math.floor(hi*per)+1]
    window += [interp(data, key, u) for u in (lo, hi)]
    return min(window), max(window)


def loss_limits(lo, hi, a, b):
    require(0 < lo <= hi and 0 < a <= b, "expected positive observations")
    r0, r1 = lo/b-1, hi/a-1
    return max(0, r0, -r1)**2, max(abs(r0), abs(r1))**2


def points(s, p, markers, axes, data):
    # Keep the time of each marker, including the extra HR marker in panel 4.
    for row in markers:
        if int(row["subject"]) != s:
            continue
        t, y, k = float(row["minute"]), float(row["observed"]), row["channel"]
        a = axes[s, k]
        dt, dy = float(a["min_per_pt"]), float(a["value_per_pt"])
        require(-dt <= t <= 500+dt, "out-of-frame marker")
        for choice in ("raw", "solid", "edge", "integer"):
            if choice == "solid" and not row["solid"]:
                continue
            if choice == "raw" and not 0 <= t <= 500:
                continue
            u = min(500, max(t, 0)) if choice == "edge" else (round(t) if choice == "integer" else t)
            if choice == "solid":
                value = float(row["solid"])
                lo, hi = float(row["solid_low"]), float(row["solid_high"])
            else:
                value = interp(data, k, u)
                lo, hi = range_over(data, k, t, dt)
            loss = (value/y-1)**2
            best, worst = loss_limits(lo, hi, y-dy, y+dy)
            require(best-1e-12 <= loss <= worst+1e-12, "marker uncertainty")
            yield dict(subject=s, channel=k, index=int(row["index"]), method=choice, t=u,
                       base=int(u < p["start"]), observed=y, value=value, loss=loss, low=best, high=worst)


def objective(s, p, entries):
    for method in ("raw", "solid", "edge", "integer"):
        for key in ("J", "J_nobase"):
            parts = [r for r in entries if r["method"] == method and
                     (key == "J" or not r["base"])]
            low, cost, high = [math.fsum(r[k] for r in parts) for k in ("low", "loss", "high")]
            yield dict(subject=s, method=method, cost=key, n=len(parts), value=cost, paper=p[key],
                       printed=int(abs(cost-p[key]) <= .00005), low=low, high=high,
                       feasible=int(low <= p[key] <= high),
                       **{k: math.fsum(r["loss"] for r in parts if r["channel"] == k)
                          for k in CHANNELS})

def responses(exe, s, p, entries):
    for paper in read("table4.csv"):
        key = paper["parameter"]
        trial = series(exe, s, "plus_"+key, spacing="step")
        require(trial["splits"][-1] == 0 and trial["max_error_ml"][-1] < 1e-6, "perturbed run")
        reversed_ends = key == "vv_min" and 1.1*p[key] > p["vv_max"]
        for method in ("raw", "integer"):
            row = dict(subject=s, parameter=key, method=method, unchanged=int(p[key] == 0),
                       reversed_ends=int(reversed_ends), error_ml=trial["max_error_ml"][-1])
            for channel in CHANNELS:
                selected = [r for r in entries if r["method"] == method and r["channel"] == channel]
                diffs = [(interp(trial, channel, r["t"])/r["observed"]-1)**2-r["loss"]
                         for r in selected]
                row[channel] = fmean(diffs)/.1
                if p[key] == 0:
                    require(max(map(abs, diffs)) == 0, "changed zero coefficient")
            yield row


def sensitivity(detail):
    def unsigned(values):
        return fmean(abs(v) for v in values)

    rules = {"signed": fmean, "absolute": unsigned, "magnitude": lambda v: abs(fmean(v)),
             "sum": lambda v: math.fsum(abs(x) for x in v), "ordered": fmean}
    for method in ("raw", "integer"):
        for name, function in rules.items():
            rows = []
            for ref in read("table4.csv"):
                key = ref["parameter"]
                selected = [r for r in detail if r["parameter"] == key and r["method"] == method
                            and (not r["reversed_ends"] or name != "ordered")]
                component = {k: function([r[k] for r in selected]) for k in CHANNELS}
                total = math.fsum(component.values())
                rows.append(dict(method=method, rule=name, parameter=key, n=len(selected),
                                 **component, total=total, printed=int(abs(total-float(ref["total"])) <= .0005),
                                 components=sum(abs(v-float(ref[k])) <= .0005
                                                for k, v in component.items()),
                                 paper_rank=int(ref["rank"])))
            for i, row in enumerate(sorted(rows, key=lambda r: -r["total"]), 1):
                yield dict(rank=i, **row)


def compare(exe, out):
    figures, bounds_rows, costs, detail, validations = [], [], [], [], []
    paths = {k: read(f"paths_{k}.csv") for k in CHANNELS}
    markers = read("markers.csv")
    axes = {(int(a["subject"]), a["channel"]): a for a in read("axes.csv")}
    for s, col in enumerate(columns(), 1):
        p = {k: float(v) for k, v in col.items()}
        for mode in METHODS:
            data = series(exe, s, mode)
            for k in CHANNELS:
                figures.extend(curves(s, p, k, mode, data, paths[k]))
            if mode == "nominal":
                bounds_rows.append(bound_test(s, p, data, paths["hr"]))
        full = series(exe, s, spacing="step")
        coarse = series(exe, s, spacing="tenth")
        entries = list(points(s, p, markers, axes, coarse))
        finer = list(points(s, p, markers, axes, full))
        cost = list(objective(s, p, entries))
        fine_cost = list(objective(s, p, finer))
        costs.extend(fine_cost)
        diff = {k: max(abs(a["value"]-b["value"]) for a, b in zip(entries, finer)
                       if a["channel"] == k) for k in CHANNELS}
        discrepancy = max(abs(a["value"]-b["value"]) for a, b in zip(cost, fine_cost))
        validations.append(dict(subject=s, **diff, cost_change=discrepancy))
        detail.extend(responses(exe, s, p, finer))
        print(f"group {s} checked, max change in cost using 0.1 vs 0.01 min {discrepancy:.3g}",
              flush=True)
    ranked = list(sensitivity(detail))
    for file, rows in [("curves", figures), ("bounds", bounds_rows), ("costs", costs),
                       ("response", detail), ("sensitivity", ranked), ("sampling", validations)]:
        write(out / (file+".csv"), rows)
    for mode in METHODS:
        results = [r for r in figures if r["phase"] == "all" and r["mode"] == mode]
        print(mode, sum(r["consistent"] for r in results), "channels;",
              sum(r["hit"] for r in results), "/", sum(r["n"] for r in results))
    for rule in ("signed", "absolute", "magnitude", "sum", "ordered"):
        q = [r for r in ranked if r["method"] == "raw" and r["rule"] == rule]
        print(rule, "top 3", [r["parameter"] for r in q[:3]],
              "total", sum(r["printed"] for r in q), "components", sum(r["components"] for r in q))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=HERE)
    args = parser.parse_args()
    compare(args.exe, args.out)
