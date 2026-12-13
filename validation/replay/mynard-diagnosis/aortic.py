"""Cross-check Fig. 4 area against Fig. 5 state *without* any simulated quantities."""
import csv
import itertools
import sys
from bisect import bisect_left
from pathlib import Path
from statistics import mean, median

source = Path(__file__).resolve().parent.parent / "mynard2012"
dest = Path(sys.argv[1])
dest.mkdir(parents=True, exist_ok=True)


def samples(filename, case, key, value):
    with (source / filename).open() as f:
        return [(float(r[key]), float(r[value])) for r in csv.DictReader(f) if r["case"] == case]


def summary(group, scale, shift, dy4, dy5):
    # Multiply time by +/-1% and translate +/-4 Fig. 5 pixels.
    # Apply possible signed half-stroke errors to both ordinates independently.
    pairs = []
    for x, area in fig4:
        t = (x - fig4[0][0]) * (.2/148) * scale + shift/1538
        if not times[0] <= t <= times[-1]:
            continue
        i = max(1, bisect_left(times, t))
        w = (t-times[i-1]) / (times[i]-times[i-1])
        state = (1-w)*zeta[i-1]+w*zeta[i]
        pairs.append((t, state, state+dy5/792, area+dy4/47.6))
    # On the plateau the ratio is well conditioned, unlike at the ends.
    plateau = [a/z for _, raw, z, a in pairs if raw >= .9]
    if len(plateau) < 30:
        raise ValueError("Insufficient plateau overlap")
    return median(plateau), plateau, pairs


with (dest / "aortic.csv").open("w", newline="") as f:
    out = csv.writer(f)
    out.writerow(["case", "t_s", "zeta_fig5", "area_fig4", "area_table", "area_hypothesis"])
    for case, mst in [("mild", .5), ("severe", .15)]:
        fig4 = samples("fig4.csv", case, "pixel", "area_cm2")
        times, zeta = zip(*samples("fig5.csv", case, "time_s", "zeta"))
        ratio, plateau, pairs = summary(case, 1, 0, 0, 0)
        nuisance = [summary(case, *s)[0] for s in itertools.product(
            (.99, 1., 1.01), (-4, 0, 4), (-3, 0, 3), (-4, 0, 4))]
        nominal = 6.8*mst
        alt = .68 if case == "severe" else nominal
        for t, _, z, area in pairs:
            out.writerow([case, t, z, area, z*nominal, z*alt])
        print("RATIO", case, "count", len(pairs), "plateau", len(plateau),
              "median", round(ratio, 6), "mst", round(ratio/6.8, 6),
              "annulus", round(ratio/mst, 6), "bounds", round(min(nuisance), 6),
              round(max(nuisance), 6))
        for area_scale in sorted({nominal, alt}, reverse=True):
            mae = mean(abs(a-z*area_scale) for _, _, z, a in pairs)
            print("AREA", case, "scale", round(area_scale, 4),
                  "MAE", round(mae, 6), "NMAE", round(mae/nominal, 6))
        # Peak comparison needs neither timing alignment nor gradient calibration.
        print("PEAK", case, "state_Fig5", max(zeta), "state_needed_by_Fig4",
              round(max(a for _, a in fig4)/nominal, 6))
