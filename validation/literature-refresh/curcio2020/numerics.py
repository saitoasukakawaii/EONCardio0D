"""Table arithmetic, two independent steady states and matched integration grids."""
import argparse
from decimal import Decimal, localcontext
from pathlib import Path
from types import SimpleNamespace

from common import LIMITS, MODES, NAMES, difference, read, series, write
from tables import FIELDS, HERE, columns, require


def initial(col):
    with localcontext() as ctx:
        ctx.prec = 46
        p = SimpleNamespace(**{k: Decimal(v) for k, v in col.items()})
        half = Decimal(".5")
        va = p.pa_set*p.ca+p.va_zero
        vv = p.total-va
        vv_zero = (p.vv_min+p.vv_max)*half
        pv = (vv-vv_zero)/p.cv
        ts = Decimal(".8")/p.hr_max
        hr = (p.hr_max+p.hr_min)*half
        work = (p.work_min+p.work_max)*half
        r = (p.r_min+p.r_max)*half
        co = (p.pa_set-pv)/r
        ed = p.v0+co/hr
        ped = p.p0*((p.k*(ed-p.v0)).exp()-1)
        vals = [p.vv_min, p.vv_max, p.pa_set, half, half, va, vv, vv_zero, pv,
                p.hr_max, ts, hr, 1/hr-ts, work, r, co, co, p.v0, ed, p.v0, ed, ped, 0, 0, 0]
        for key, v in zip(FIELDS[27:52]+["diastole"], vals+[1/p.hr_max-ts]):
            printed = Decimal(col[key])
            tol = half*Decimal(1).scaleb(printed.as_tuple().exponent)
            name = "diastole_59" if key == "diastole" and v == 1/p.hr_max-ts else key
            yield dict(name=name, printed=col[key], computed=float(v), tol=float(tol),
                       delta=float(v-printed), within=int(abs(v-printed) <= tol))


def ref(directory, s, mode):
    d = read(directory / f"{s}-{mode}.csv")
    data = {k: [float(row[k]) for row in d] for k in ["minute", *NAMES]}
    require(data["minute"] == list(range(1 if mode == "equilibrium" else 501)), "reference grid")
    return data


def numeric(exe, directory, out):
    stars, checks, summary = [], [], []
    for subject, col in enumerate(columns(), 1):
        stars.extend(dict(subject=subject, **r) for r in initial(col))
        eq = series(exe, subject, "equilibrium")
        target = ref(directory, subject, "equilibrium")
        require(all(difference(eq, target, k) < 1e-7 for k in NAMES), "equilibrium")
        records = {}
        for mode in MODES:
            reference = ref(directory, subject, mode)
            previous = None
            for n in (100, 200, 400):
                actual = series(exe, subject, mode, n)
                if n == 100:
                    records[mode] = actual
                delta = {k: difference(actual, reference, k) for k in NAMES}
                require(all(delta[k] < tol for k, tol in LIMITS.items()), str(delta))
                step = {"step_"+k: difference(actual, previous, k) if previous else ""
                        for k in LIMITS}
                checks.append(dict(subject=subject, mode=mode, steps_per_min=n,
                                   error_ml=actual["max_error_ml"][-1],
                                   splits=int(actual["splits"][-1]), depth=int(actual["depth"][-1]),
                                   **delta, **step))
                previous = actual
            summary.append(dict(subject=subject, mode=mode,
                                **{k: records[mode][k][-1] for k in NAMES}))
        for mode in ["equilibrium", "rounded", "log10"]:
            a = eq if mode == "equilibrium" else series(exe, subject, mode)
            summary.append(dict(subject=subject, mode=mode, **{k: a[k][-1] for k in NAMES}))
        if subject == 2:
            require(records["nominal"] == records["no_refill"], "zero refill changed a state")
    write(out / "initial.csv", stars)
    write(out / "numerical.csv", checks)
    write(out / "states.csv", summary)
    print("Star checks including separate Eq. 59", sum(r["within"] for r in stars), "/", len(stars))
    for r in stars:
        if r["within"] == 0:
            print(r["subject"], r["name"], r["printed"], r["computed"])
    print("RK4 vs DOP853, absolute maxima over minutes 0..500")
    for n in [100, 200, 400]:
        print(n, {k: f"{max(r[k] for r in checks if r['steps_per_min'] == n):.4g}"
                  for k in [*NAMES, "error_ml", "splits"]})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe", type=Path, required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    numeric(args.exe, args.reference.resolve(), args.out)
