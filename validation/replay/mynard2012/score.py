"""Area residuals across the sampled interval. Prescribed pressures are never scored."""
import csv
import bisect
import math
from pathlib import Path
import sys

folder = Path(sys.argv[1])
with (folder / "replay.csv").open() as f:
    data = list(csv.DictReader(f))
spec = {"normal": (59, 6.8), "mild": (162, 3.4), "severe": (204, 1.02)}
with Path(__file__).with_name("fig5.csv").open() as f:
    observed = list(csv.DictReader(f))
passed = True
severe_passed = False
with (folder / "metrics.csv").open("w", newline="") as f:
    out = csv.writer(f)
    out.writerow(["case", "samples", "input_peak_mmHg", "fig4_peak_cm2", "eon_peak_cm2",
                  "mae_cm2", "rmse_cm2", "max_abs_cm2", "mae_over_amax", "max_solver_error_cm2"])
    for name, (n, amax) in spec.items():
        subset = [r for r in data if r["case"] == name]
        assert len(subset) == n

        def values(key):
            result = [float(r[key]) for r in subset]
            assert all(math.isfinite(v) for v in result)
            return result

        ref, model, exact = map(values, ["fig4_cm2", "eon_cm2", "analytic_cm2"])
        error = [abs(a-b) for a, b in zip(model, ref)]
        solver = max(abs(a-b) for a, b in zip(model, exact))
        mae = sum(error)/n
        rmse = math.sqrt(sum(e*e for e in error)/n)
        numbers = [max(values("dp_mmHg")), max(ref), max(model), mae, rmse,
                   max(error), mae/amax, solver]
        report = [name, str(n), *(f"{v:.8g}" for v in numbers)]
        out.writerow(report)
        print("RESULT", ",".join(report))
        passed &= solver <= 1e-7
        if name == "severe":
            severe_passed = mae/amax <= 0.05
            print("FIG4 severe area", "PASS" if severe_passed else "FAIL")
        else:
            passed &= mae/amax <= 0.05
        if name == "normal":
            continue
        timeline = values("time_s")
        errors = []
        for row in observed:
            if row["case"] != name:
                continue
            t = float(row["time_s"])
            if t > timeline[-1]:  # no extrapolation between panels
                continue
            i = max(1, bisect.bisect_left(timeline, t))
            w = (t-timeline[i-1]) / (timeline[i]-timeline[i-1])
            z = (model[i-1]*(1-w) + model[i]*w)/amax
            errors.append(abs(z-float(row["zeta"])))
        assert len(errors) >= 140
        mean = sum(errors) / len(errors)
        print("FIG5", name, "N", len(errors), "zeta MAE", mean, "max", max(errors))
        passed &= mean <= .05
if "--strict" in sys.argv:
    passed &= severe_passed
if not passed:
    sys.exit("Outside predeclared digitization or integration tolerance")
