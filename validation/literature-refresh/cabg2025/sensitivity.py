"""Post hoc sensitivity to parameters omitted from the 0D description."""
import argparse
from dataclasses import replace
from pathlib import Path
import tempfile

from scipy.optimize import brentq

from common import ROOT, LEVELS, check, curve, integral, read, write
from loop import Assumptions, CycleLimit, calibrate, model, solve
from reconstruct import STEPS, comparison


def attenuation(exe, temp, rm, folder):
    base = Assumptions()

    def graphic(level):
        t, q = curve(ROOT/f"figure/zero_{level}.csv")
        return integral(t, q)/t[-1]

    target = graphic(50)/graphic(0)
    normal = solve(exe, temp, model(0, rm), False)[1]["Zpa"]
    iterations = []

    def residual(length):
        hyp = replace(base, length_m=length)
        flux = solve(exe, temp, model(50, rm, hyp), False)[1]["Zpa"]
        iterations.append(dict(length_m=length, q0=normal, q50=flux,
                               ratio=flux/normal, target=target, residual=flux/normal-target))
        return flux/normal-target

    low, high = base.length_m*.25, base.length_m*3.
    if residual(low)*residual(high) > 0:
        write(folder/"length.csv", iterations)
        return None
    length = brentq(residual, low, high, xtol=1e-9)
    check(abs(residual(length)) < 1.e-7, "length solution")
    write(folder/"length.csv", iterations)
    print("ratio-derived length, mm", length*1000, flush=True)
    return replace(base, length_m=length)


def explore(exe, trace, folder, temp):
    nominal = Assumptions()
    history, results, limits = [], [], []
    rm = calibrate(exe, temp, nominal, history, "primary")
    splits = {int(r["reduction"]): float(r["split_s"]) for r in read(ROOT/"figure/q_axes.csv")
              if r["panel"] == "zero"}
    options = {
        "shorter": replace(nominal, length_m=.5*nominal.length_m),
        "longer": replace(nominal, length_m=1.5*nominal.length_m),
        "half": replace(nominal, vascular_fraction=.05),
        "double": replace(nominal, vascular_fraction=.20),
        "example": replace(nominal, reference="example"),
        "zero": replace(nominal, reference="zero"),
        "pump": replace(nominal, source_drop=False),
    }
    fit = attenuation(exe, temp, rm, folder)
    if fit is not None:
        options["ratio"] = fit
    for name, hyp in options.items():
        r = rm if name in ("shorter", "longer", "ratio") else calibrate(exe, temp, hyp, history, name)
        write(folder/"iterations.csv", history)
        for level in LEVELS:
            n = STEPS[level]
            if level >= 75 and hyp.length_m < .85*nominal.length_m:
                n *= 2
            cfg = model(level, r, hyp, n)
            try:
                output = solve(exe, temp, cfg)
            except CycleLimit as error:
                out = error.report
                limits.append(dict(scenario=name, reduction=level, n=n, cycles=out["cycles"],
                                   beat_error=out["beat_error"], worst=out["beat_error_channel"],
                                   exit_code=2))
                write(folder/"limits.csv", limits)
                print("retry with same tolerance", name, level, error, flush=True)
                output = solve(exe, temp, dict(cfg, max_cycles=960))
            results.append(comparison(trace, name, level, n, *output, hyp, splits[level]))
            write(folder/"summary.csv", results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT/"sensitivity")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        explore(args.exe.resolve(), args.trace.resolve(), args.out, Path(tmp))


if __name__ == "__main__":
    main()
