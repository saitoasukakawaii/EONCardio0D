"""Independent RC/RCR replay. Only the native executable integrates a network."""
import argparse
import csv
import io
import math
from pathlib import Path
import subprocess

from identify import identify

# Repository checks, specified separately from agreement with printed extrema.
PAPER_MMHG = 1.0
BALANCE_ML = 1e-8
ALGEBRA = 1e-8
TABLE3 = (114.60, 62.12)


def require(test, context):
    if not test:
        raise ValueError(context)


def pressure(t, initial, square, ts, peak, r, c):
    """Continuous half-sine or rectangular forcing and passive runoff."""
    a = 1/(r*c)
    u = min(t, ts)
    if square:
        response = -r*peak*math.expm1(-a*u)
    else:
        w = math.pi/ts
        response = peak/c*(a*math.sin(w*u)-w*math.cos(w*u)
                           + w*math.exp(-a*u))/(a*a+w*w)
    return (initial*math.exp(-a*u)+response)*math.exp(-a*(t-u))


def periodic(period, *params):
    r, c = params[-2:]
    return pressure(period, 0., *params)/(-math.expm1(-period/(r*c)))


def cases():
    # Bandoła Table 3, printed durations and amplitude, no refit.
    params = (False, .28, 207.49, 1.812621, .550099)
    yield "bandola_start", .7, params, 65., (70, 140, 280, 560, 1120)
    yield "bandola_periodic", .7, params, periodic(.7, *params), (70, 140, 280, 560, 1120)
    # Fazeli & Hahn equations 5–8, synthetic beats at fixed mean flow.
    for fraction in (.2, .4, .6, .8):
        params = (True, fraction, 80/fraction, 1.2, 1.5)
        yield f"fazeli_{round(fraction*100)}", 1., params, periodic(1., *params), (100, 200)


def inspect(raw, name, period, params, initial, n):
    square, ts, peak, r, c = params
    rows = list(csv.DictReader(io.StringIO(raw)))
    require(len(rows) == n, "missing samples")
    h = period/n
    rc, rcr = [initial], [initial + (.05*peak if square else 0)]
    error = balance = algebra = stroke = 0.
    for i, row in enumerate(rows, 1):
        values = [float(row[k]) for k in
                  ("time_s", "q_in", "q_out", "p_rc", "p_rcr", "volume_ml", "residual_ml")]
        require(all(map(math.isfinite, values)), "nonfinite trace")
        t, q, out, pc, pin, volume, residual = values
        require(abs(t-i*h) < 1e-10, "sample time")
        mid = (i-.5)*h
        expected = 0 if mid >= ts else peak*(1 if square else math.sin(math.pi*mid/ts))
        algebra = max(algebra, abs(q-expected), abs(pin-pc-.05*q), abs(out-pc/r), abs(volume-c*pc))
        error = max(error, abs(pc-pressure(i*h, initial, *params)))
        balance = max(balance, abs(residual))
        stroke += h*q
        rc.append(pc)
        rcr.append(pin)
    require(algebra <= ALGEBRA and balance <= BALANCE_ML, (name, algebra, balance))
    require(error <= (1e-7 if square else .08*(70/n)**2), (name, n, error))
    if square:
        require(abs(rc[-1]-initial) < 1e-7 and abs(stroke-80) < 1e-8, name)
        require(abs(max(rc)-pressure(ts, initial, *params)) < 1e-7, name)
        mean = h*(sum(rc[1:-1])+(rc[0]+rc[-1])/2)/period
        require(abs(mean-96) < 1e-6, (name, mean))
    result = dict(case=name, steps=n, stroke_ml=stroke, max_error_mmhg=error,
                  balance_ml=balance, max_algebra=algebra)
    for key, trace in (("rc", rc), ("rcr", rcr)):
        result[key+"_max"] = max(trace)
        result[key+"_min"] = min(trace)
        if not square:
            for label, value, target in zip(("max", "min"), (max(trace), min(trace)), TABLE3):
                result[key+"_"+label+"_delta"] = value-target
                result[key+"_"+label+"_status"] = "PASS" if abs(value-target) <= PAPER_MMHG else "FAIL"
    if square:
        recovered = identify(max(rc), min(rc), mean, period, c)
        for key, target in (("tau_s", r*c), ("ejection_s", ts), ("stroke_ml", 80),
                            ("resistance_mmhg_s_ml", r), ("peak_flow_ml_s", peak)):
            require(abs(recovered[key]/target-1) < 1e-6, (name, key, recovered))
            result["inferred_"+key] = recovered[key]
    return result


def run(exe, dest, include_archived=False):
    dest.mkdir(parents=True, exist_ok=False)
    results = []
    for name, period, params, initial, grids in cases():
        if not params[0] and not include_archived:
            continue
        previous = None
        for n in grids:
            args = (int(params[0]), period, *params[1:], .05, initial, n)
            data = " ".join(map(str, args))+"\n"
            base = dest/f"{name}-{n}"
            base.with_suffix(".txt").write_text(data)
            proc = subprocess.run([exe], input=data, text=True, capture_output=True, timeout=30)
            base.with_suffix(".csv").write_text(proc.stdout)
            base.with_suffix(".log").write_text(proc.stderr)
            proc.check_returncode()
            row = inspect(proc.stdout, name, period, params, initial, n)
            if previous is not None and not params[0]:
                require(3.8 < previous/row["max_error_mmhg"] < 4.2, "midpoint refinement")
            previous = row["max_error_mmhg"]
            results.append(row)
    maxima = [r["rc_max"] for r in results if r["case"].startswith("fazeli") and r["steps"] == 200]
    require(all(a > b for a, b in zip(maxima, maxima[1:])), "square-wave peak ordering")
    with (dest/"summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in results for k in row)), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--strict", action="store_true", help="include archived runs and fail on any Table 3 discrepancy")
    args = parser.parse_args()
    rows = run(args.native.resolve(), args.out, args.strict)
    failed = sum(v == "FAIL" for row in rows for v in row.values())
    print(len(rows), "numerical checks passed.")
    if args.strict:
        print("Table 3 misses across scenarios/grids:", failed)
    else:
        print("Table 3 archived, skipped.")
    if args.strict and failed:
        raise SystemExit(2)
