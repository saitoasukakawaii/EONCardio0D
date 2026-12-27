"""Tables I-III and the R3 step of Avanzolini et al. (1988), PMID 3346090."""
import argparse
from decimal import Decimal
import math
from pathlib import Path
import tempfile

from common import BASE, ROOT, check, run, save_case, write

NAMES = "P_AO Q_S1 P_SA Q_S2 P_SV V_RV P_PA Q_P1 P_PD Q_P2 P_PV V_LV".split()
FIELDS = [f"X{i+1}" for i in range(12)] + [f"DX{i+1}" for i in range(12)]
FIELDS += "PLV PRV LVOF RVIF RVOF LVIF".split()
INIT = ("71.132 8.8900 70.537 67.359 3.3268 105.46 "
        "13.416 0.78612 13.392 23.830 11.295 112.76").split()
PRINT = ("71.112 8.8880 70.516 67.337 3.3285 105.52 "
         "13.417 0.78636 13.393 23.836 11.294 112.76 "
         "-40.400 -5.4654 -40.033 -41.318 1.1952 43.433 "
         "-8.7373 -3.4281 -8.6330 -102.67 0.40652 4.8520 "
         "11.276 3.1655 0.00000e+00 43.433 0.00000e+00 4.8520").split()


def half_last(s):
    mantissa, _, exponent = s.partition("e")
    return .5*10.**(int(exponent or 0)-len(mantissa.split(".")[1]))


def precision_bounds():
    """Post hoc necessary bounds, conditional on exact printed coefficients.

    Only two momentum equations are required. All volume weights are
    nonnegative. Keep arithmetic decimal through the bound calculation.
    """
    def interval(string):
        value = Decimal(string)
        radius = Decimal(".5").scaleb(value.as_tuple().exponent)
        return value-radius, value+radius

    weights = list(map(Decimal, ".22 0 1.46 0 20 1 .09 0 2.67 0 46.7 1".split()))

    def volume(state):
        return sum(a*b for a, b in zip(weights, state, strict=True))

    initial = volume(map(Decimal, INIT))
    init_lo, init_hi = map(volume, zip(*(interval(s) for s in INIT)))
    lo, hi = (dict(zip(FIELDS, values, strict=True))
              for values in zip(*(interval(s) for s in PRINT)))
    for dest, src, flow, dx, r, l in (
            ("X9", "X7", "X8", "DX8", ".03376", ".00075"),
            ("X11", "X9", "X10", "DX10", ".1013", ".00308")):
        lo[dest] = max(lo[dest], lo[src]-Decimal(r)*hi[flow]-Decimal(l)*hi[dx])
        check(lo[dest] <= hi[dest], "empty final pressure interval")
    lower = volume(lo[name] for name in FIELDS[:12])
    return initial, init_lo, init_hi, lo["X9"], lo["X11"], lower


def terminal(row):
    return tuple(row[k] for k in NAMES)


def circuit(t, state, period=.8, r3=1., pi=math.pi, positive=max):
    """Independent pressure, current and volume coordinates of Table I."""
    a, i, b, j, v, vr, c, k, d, l, w, vl = state
    age = t % period
    ts = .16 + .3*period
    act = .5*(1-math.cos(2*pi*age/ts)) if age < ts else 0.
    left = 50*act + (.1+1.375*act)*vl
    right = 24*act + (.03+.3288*act)*vr
    av, tv = positive(left-a, 0.)/(.08+.003751), positive(v-right, 0.)/.003751
    pv, mv = positive(right-c, 0.)/(.0175+.003751), positive(w-left, 0.)/.003751
    dx = ((av-i)/.22, (a-.0675*i-b)/.000825, (i-j)/1.46,
          (b-r3*j-v)/.0036, (j-tv)/20, tv-pv,
          (pv-k)/.09, (c-.03376*k-d)/.00075, (k-l)/2.67,
          (d-.1013*l-w)/.00308, (l-mv)/46.7, mv-av)
    return dx, (left-.08*av, right-.0175*pv, av, tv, pv, mv)


def outputs(row):
    # Use solver channels for all six directly observed quantities.
    dx, other = circuit(row["time_s"], terminal(row))
    obs = (row["P_LV"]-.08*row["Q_AV"], row["P_RV"]-.0175*row["Q_RVOT"],
           row["Q_AV"], row["Q_TV"], row["Q_RVOT"], row["Q_MV"])
    check(max(abs(a-b) for a, b in zip(other, obs)) < 1e-9, "pressure/valve convention")
    return terminal(row)+dx+obs


def compare(row):
    values = outputs(row)
    check(len(values) == len(FIELDS) == len(PRINT) == 30, "Table III coverage")
    for key, s, actual in zip(FIELDS, PRINT, values):
        err, scale = abs(actual-float(s)), max(1., abs(float(s)))
        yield dict(field=key, table_III=s, rk4=actual, absolute=err,
                   scaled=err/scale, last_unit_half=half_last(s),
                   printed=int(err <= half_last(s)), engineering=int(err <= .001*scale))


def reference():
    import numpy as np
    from scipy.integrate import solve_ivp
    t = np.arange(1, 6401)*.00025
    initial = list(map(float, INIT))
    sol = solve_ivp(lambda s, x: circuit(s, x)[0], (0., 1.6), initial,
                    method="DOP853", rtol=2e-12, atol=1e-13, max_step=.0005, t_eval=t)
    check(sol.success and sol.y.shape == (12, 6400), "DOP853")
    return sol.y.T


def verify(exe, folder, temp):
    import numpy as np
    ref = reference()
    state, convergence = [], []
    for n in (800, 1600, 3200, 6400):
        case = BASE
        if n > 800:
            case = temp / f"n{n}.yaml"
            case.write_text(BASE.read_text(encoding="utf-8").replace("total_steps: 800", f"total_steps: {n}"),
                            encoding="utf-8")
        report, rows = run(exe, case, temp, "--energy")
        check(len(rows) == n and report["duration_s"] == 1.6, "length")
        every = len(ref)//n
        other = ref[every-1::every]
        x = np.array([terminal(r) for r in rows])
        check(np.isfinite(x).all(), "state")
        for i, name in enumerate(NAMES):
            end = x[-1, i]
            delta = x[:, i]-other[:, i]
            state.append(dict(n=n, field=name, final=float(end), dop853=float(other[-1, i]),
                              final_abs=float(abs(delta[-1])), max_abs=float(max(abs(delta))),
                              rms=float(np.sqrt(np.mean(delta**2)))))
        gap = abs(x[-1]-ref[-1])/np.maximum(1., abs(ref[-1]))
        energy = report["energy"]
        convergence.append(dict(n=n, dt_s=report["dt_s"], max_endpoint_scaled=float(gap.max()),
                                limiting=NAMES[int(gap.argmax())],
                                drift_ml=report["volume_max_residual_ml"],
                                active_j=energy["active_j"], lost_j=energy["loss_j"],
                                energy_error_j=energy["balance_error_j"]))
        check(report["volume_max_residual_ml"] <= 1.e-8, "volume drift")
        if n == 800:
            baseline = rows
            table = list(compare(rows[-1]))
            write(folder / "table3.csv", table)
            print("Table III (n=30), printed / engineering",
                  sum(a["printed"] for a in table), sum(a["engineering"] for a in table))
            for row in table:
                if not row["engineering"]:
                    print("  outside engineering limit", row)
        if n == 6400:
            check(gap.max() < 1.e-4, "fine-grid terminal state")
    write(folder / "convergence.csv", convergence)
    write(folder / "independent.csv", state)
    print("RK4 vs DOP853, max scaled endpoint discrepancies",
          [a["max_endpoint_scaled"] for a in convergence])
    return baseline


def cycle(start, rows, beat):
    def mean(field):
        return (math.fsum(r[field] for r in rows)+.5*(start[field]-rows[-1][field]))/len(rows)
    aorta = [start["P_AO"]] + [r["P_AO"] for r in rows]
    return dict(beat=beat, r3=1 if beat <= 2 else 2, p_min=min(aorta), p_max=max(aorta),
                p_mean=mean("P_AO"), pulse=max(aorta)-min(aorta), venous=mean("P_SV"),
                rv_ml=.002*math.fsum(r["Mean_Q_RVOT"] for r in rows),
                lv_ml=.002*math.fsum(r["Mean_Q_AV"] for r in rows))


def challenge(exe, folder, temp, baseline):
    import yaml
    config = yaml.safe_load(BASE.read_text(encoding="utf-8"))
    before = baseline[-1]
    # All other quantities are algebraic. At this phase boundary the
    # periodic activation starts at the same value on both runs.
    for m in config["modules"]:
        if "Vinit" in m:
            m["Vinit"] = before["V_"+m["name"]]
        if "Qinit" in m:
            m["Qinit"] = before["Q_"+m["name"]]
        if m["name"] == "S2":
            m["R"] = 2.
    config.update(duration_s=32., total_steps=16000)
    (temp/"changed").mkdir()
    case = save_case(temp, "r3", config)
    report, rows = run(exe, case, temp/"changed", "--energy")
    check(len(rows) == 16000 and report["volume_max_residual_ml"] < 1.e-8, "R3 volume")
    check(abs(report["volume_initial_ml"]-967.82964) < 1.e-9, "restart")
    base = cycle(baseline[399], baseline[400:], 2)
    cycles = [base]
    for beat in range(40):
        block = rows[400*beat:400*(beat+1)]
        cycles.append(cycle(before, block, beat+3))
        before = block[-1]
    metrics = ("p_mean", "pulse", "rv_ml")
    for row in cycles:
        for field in metrics:
            row[field+"_pct"] = 100*(row[field]/base[field]-1)
    write(folder / "peripheral_step.csv", cycles)
    print("R3 step, percent change in mean / pulse / RV output at 10 and 40 beats",
          [[r[k+"_pct"] for k in metrics] for r in (cycles[10], cycles[40])])
    check(max(abs(cycles[-1][k]-cycles[-2][k]) for k in metrics) < 1.e-4, "late R3 state")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT/"base")
    args = parser.parse_args()
    print("Initial volume / rounding limits / final lower bounds X9, X11, volume",
          *precision_bounds())
    with tempfile.TemporaryDirectory() as tmp:
        rows = verify(args.exe.resolve(), args.out, Path(tmp))
        challenge(args.exe.resolve(), args.out, Path(tmp), rows)


if __name__ == "__main__":
    main()
