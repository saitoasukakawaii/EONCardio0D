"""Same-phase LV pressure and volume consistency, independent of the solver."""
import argparse
import bisect
import csv
import math
from pathlib import Path
import sys

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def finite(x):
    x = float(x)
    if not math.isfinite(x):
        raise ValueError("nonfinite reading or parameter")
    return x


def axis(data):
    left, right, t0, t1, bottom, top, y0, y1 = map(finite, data["axis"])
    if not (right > left and bottom > top and t1 > t0 and y1 > y0):
        raise ValueError("invalid plot axes")
    return [(t0+(finite(x)-left)*(t1-t0)/(right-left),
             y0+(bottom-finite(y))*(y1-y0)/(bottom-top)) for x, y in data["xy"]]


def series(points):
    times, values = zip(*points)
    if len(times) < 2 or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("expected increasing sample times")
    return times, values


def bracket(data, t):
    times, values = data
    i = bisect.bisect_left(times, t)
    if i < len(times) and t == times[i]:
        return values[i], values[i], values[i]
    if i == 0 or i == len(times):
        raise ValueError("refusing to extrapolate")
    a, b = values[i-1], values[i]
    u = (t-times[i-1])/(times[i]-times[i-1])
    return min(a, b), a+(b-a)*u, max(a, b)


def elastance(lv, t):
    if lv["activation"] != "cosine":
        raise ValueError("requires cosine LV")
    rise, fall = finite(lv["rise"]), finite(lv["fall"])
    ep, ea = finite(lv["Ep"]), finite(lv["Ea"])
    if min(rise, fall, ep) <= 0 or ea < 0 or rise+fall > 1:
        raise ValueError("invalid cosine parameters")
    age = (t-finite(lv["start"])) % 1
    if age < rise:
        a = (1-math.cos(math.pi*age/rise))/2
    elif age < rise+fall:
        a = (1+math.cos(math.pi*(age-rise)/fall))/2
    else:
        a = 0
    return ep+ea*a


def feasible_scale(rows):
    """Project lo_i + s_i*k <= V0 <= hi_i + s_i*k onto k."""
    lower, upper = -math.inf, math.inf
    for i in rows:
        for j in rows:
            slope = i["sweep_ml"]-j["sweep_ml"]
            rhs = j["hi_ml"]-i["lo_ml"]
            if slope > 0:
                upper = min(upper, rhs/slope)
            elif slope < 0:
                lower = max(lower, rhs/slope)
            elif rhs < 0:
                return None
    return (lower, upper) if lower <= upper else None


def robustness(rows, v0, kg_case):
    """Count single deletions that restore compatibility, without re-reading curves."""
    fixed = free = joint = 0
    for n in range(len(rows)):
        subset = rows[:n]+rows[n+1:]
        lo = max(r["lo_ml"] for r in subset)
        hi = min(r["hi_ml"] for r in subset)
        fixed += lo <= v0 <= hi
        free += lo <= hi
        if kg_case:
            joint += feasible_scale(subset) is not None
    return dict(loo_fixed=fixed, loo_free_v0=free, loo_joint=joint if kg_case else "")


def compare(obs, config, kg, mode, dp, dv):
    if config["hr"] != 60 or mode not in ("linear", "bracket"):
        raise ValueError("expected a one-second cycle and a known sampling policy")
    if min(finite(dp), finite(dv)) < 0:
        raise ValueError("negative tolerance")
    lv, = [m for m in config["modules"] if m["name"] == "LV"]
    area = [finite(m["area"]) for m in config["modules"]
            if m["type"] == "Diaphragm" and m["ventricle"] == "LV"]
    if len(area) > 1 or (area and area[0] <= 0):
        raise ValueError("invalid LV diaphragm")
    pressure = series(axis(obs["P_LV"]))
    times, volumes = series(axis(obs["V_LV"]))
    rows = []
    for t, v in zip(times, volumes):
        if not pressure[0][0] <= t <= pressure[0][-1]:
            continue
        pmin, p, pmax = bracket(pressure, t)
        if mode == "linear":
            pmin = pmax = p
        e = elastance(lv, t)
        ext = finite(lv["Pext"])
        sweep = 1e6*area[0]*bracket(kg, t)[1] if area else 0.
        rows.append(dict(t_s=t, volume_ml=v, pressure_mmhg=p, pmin_mmhg=pmin,
                         pmax_mmhg=pmax, elastance=e, sweep_ml=sweep,
                         lo_ml=v-dv-(pmax+dp-ext)/e, hi_ml=v+dv-(pmin-dp-ext)/e))
    if len(rows) < 2:
        raise ValueError("insufficient overlapping samples")
    return rows, finite(lv["V0"])


def summary(rows, v0, k):
    lo = [r["lo_ml"]+k*r["sweep_ml"] for r in rows]
    hi = [r["hi_ml"]+k*r["sweep_ml"] for r in rows]
    return dict(k=k, v0_ml=v0, compatible=sum(a <= v0 <= b for a, b in zip(lo, hi)),
                total=len(rows), lower_ml=max(lo), upper_ml=min(hi),
                lower_at_s=rows[lo.index(max(lo))]["t_s"], upper_at_s=rows[hi.index(min(hi))]["t_s"],
                gap_ml=max(0., max(lo)-min(hi)))


def inputs():
    readings = yaml.safe_load((ROOT/"validation/val/readings.yaml").read_text(encoding="utf8"))
    with (HERE/"kg.csv").open(newline="", encoding="utf8") as f:
        kg = series([((finite(r["x"])-315)/1247, (331-finite(r["y"]))*0.03/664)
                     for r in csv.DictReader(f)])
    cases = {"ks_simple": "ks_simple", "ks_full": "ks_full", "sharma": "sharma",
             "diagnostic": "ks_full", "joint_sharma": "sharma"}
    for name, case in cases.items():
        path = HERE.parent/"ks-motion/diagnostic.yaml" if name == "diagnostic" else ROOT/f"examples/{name}.yaml"
        cfg = yaml.safe_load(path.read_text(encoding="utf8"))
        yield name, case, readings[case], cfg, kg


def run(dp=1., dv=2., samples=False):
    for name, case, obs, cfg, kg in inputs():
        for mode in ("linear", "bracket"):
            rows, v0 = compare(obs, cfg, kg, mode, dp, dv)
            meta = dict(model=name, mode=mode, dp_mmhg=dp, dv_ml=dv)
            if samples:
                for row in rows:
                    yield {**meta, **row}
                continue
            kg_case = case == "ks_full"
            interval = feasible_scale(rows) if kg_case else None
            sensitivity = robustness(rows, v0, kg_case)
            for k in ((0, -1, 1) if kg_case else (0,)):
                yield {**meta, **summary(rows, v0, k),
                       "any_scale": ("yes" if interval else "no") if kg_case else "n/a",
                       "k_min": interval[0] if interval else "", "k_max": interval[1] if interval else "",
                       **(sensitivity if k == 0 else dict.fromkeys(sensitivity, ""))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dp", type=float, default=1., help="pressure tolerance in mmHg")
    parser.add_argument("--dv", type=float, default=2., help="volume tolerance in mL")
    parser.add_argument("--samples", action="store_true", help="emit unshifted individual constraints")
    args = parser.parse_args()
    data = list(run(args.dp, args.dv, args.samples))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
