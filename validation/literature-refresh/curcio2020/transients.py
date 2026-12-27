"""Additional checks at startup and at both flow discontinuities."""
import argparse
from pathlib import Path

from common import LIMITS, MODES, NAMES, difference, read, series, write
from tables import HERE, require

GRIDS = (100, 200, 400, "controlled")


def reference(directory, s, mode, part):
    suffix = "" if part == "minute" else "-probes"
    d = read(directory / f"{s}-{mode}{suffix}.csv")
    return {k: [float(r[k]) for r in d] for k in ["minute", *NAMES]}


def compare(actual, ref):
    require(actual["minute"] == ref["minute"], "different time nodes")
    delta = {k: difference(actual, ref, k) for k in LIMITS}
    count = {k+"_out": sum(abs(a-b) > tol for a, b in zip(actual[k], ref[k]))
             for k, tol in LIMITS.items()}
    err, peak = max((abs(a-b)/LIMITS[k], t) for k in LIMITS for t, a, b in
                    zip(ref["minute"], actual[k], ref[k]))
    return dict(**delta, **count, peak_ratio=err, peak_min=peak)


def check(exe, directory, tight, out):
    summary, stats, tolerances = [], [], []
    for s in range(1, 5):
        compact = []
        for mode in MODES:
            for part in ("minute", "probes"):
                base = reference(directory, s, mode, part)
                ref = reference(tight, s, mode, part)
                require(base["minute"] == ref["minute"], "reference grid")
                ref_diff = {k: difference(base, ref, k) for k in NAMES}
                tolerances.append(dict(subject=s, mode=mode, part=part, **ref_diff))
                require(all(ref_diff[k] < tol/1000 for k, tol in LIMITS.items()),
                        "reference discrepancy")
                for i, t in enumerate(ref["minute"]):
                    compact.append(dict(mode=mode, part=part, minute=t,
                                        **{k: format(ref[k][i], ".15g") for k in LIMITS}))
                for n in GRIDS:
                    data = series(exe, s, mode, n, part)
                    metrics = compare(data, ref)
                    summary.append(dict(subject=s, mode=mode, grid=n, part=part, **metrics))
                    if n == "controlled" and part == "minute":
                        fields = ("max_error_ml", "splits", "checks", "rejected", "level",
                                  "largest_ratio", "accepted_ratio", "local_error_ml")
                        stats.append(dict(subject=s, mode=mode,
                                          **{k: data[k][-1] for k in fields}))
                    if n != 100:
                        require(metrics["peak_ratio"] < 1, "refinement did not meet the limit")
        write(out / f"pressure_{s}.csv", compact)
    write(out / "transients.csv", summary)
    write(out / "steps.csv", stats)
    write(out / "reference.csv", tolerances)
    print("DOP853 tolerance change", {k: max(r[k] for r in tolerances) for k in LIMITS})
    for n in GRIDS:
        group = [r for r in summary if r["grid"] == n and r["part"] == "probes"]
        print(n, "maxima", {k: max(r[k] for r in group) for k in LIMITS}, "outside",
              sum(r[k+"_out"] for k in LIMITS for r in group))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe", type=Path, required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--tight", type=Path, required=True)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    check(args.exe, args.reference.resolve(), args.tight.resolve(), args.out)
