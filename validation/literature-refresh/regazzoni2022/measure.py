"""Apply the prespecified direct checks in protocol.md without solving a model."""
import argparse
import json
import math
from pathlib import Path
import subprocess

from common import (L, PANELS, R, ROOT, UNIT, VESSELS, check, grid, integral, read, write)


def running(t, y):
    total, out = 0., [0.]
    for a, b, u, v in zip(t, t[1:], y, y[1:]):
        total += (b-a)*.5*(u+v)
        out.append(total)
    return out


def compare(t, values, exe):
    rows = []
    for field, y in values.items():
        text = "time,y\n"+"".join(f"{s},{v}\n" for s, v in zip(t, y))
        result = json.loads(subprocess.check_output(
            [exe, "signal", "time", "y"], input=text, text=True))
        area = integral(t, y)
        check(result["points"] == len(t) and result["repeated_intervals"] == 0 and
              abs(result["duration_s"]-t[-1]) < 1.e-12 and
              abs(area-result["integral"]) < 1.e-12 and
              abs(result["time_mean"]-area/t[-1]) < 1.e-12 and
              abs(area-result["positive_integral"]+result["negative_integral"]) < 1.e-12,
              "eon-trace "+field)
        unit = "J" if field in PANELS["stored"] else "W"
        rows.append(dict(field=field, unit=unit, initial=y[0], final=y[-1], low=min(y),
                         high=max(y), integral=area, mean=area/t[-1],
                         positive_integral=result["positive_integral"],
                         negative_integral=result["negative_integral"]))
    return rows


def analyze(t, d, duration):
    def add(fields):
        return tuple(map(math.fsum, zip(*(d[k] for k in fields))))

    def row(case, unit, a, b, limit):
        check(len(t) == len(a) == len(b), case)
        err = [x-y for x, y in zip(a, b)]
        peak = max(range(len(t)), key=lambda i: abs(err[i]))
        rms = math.sqrt(math.fsum(e*e for e in err)/len(err))
        score = rms if unit == "W" else abs(err[peak])
        return dict(case=case, unit=unit, rms=rms, max_abs=abs(err[peak]),
                    time_of_max_s=t[peak], final_error=err[-1],
                    test="rms" if unit == "W" else "max", limit=limit,
                    within_limit="" if limit is None else int(score <= limit))

    net = add(("active", "dissipated"))
    change = [u-d["M"][0] for u in d["M"]]
    balance = [
        row("Eq13", "W", d["dM"], net, .05),
        row("active_sum", "W", d["active"], add(PANELS["active"]), .05),
        row("loss_sum", "W", [-w for w in d["dissipated"]], add(PANELS["loss"]), .05),
        row("net_vs_energy_change", "J", running(t, net), change, .02),
        row("dM_vs_energy_change", "J", running(t, d["dM"]), change, .02),
        row("stored_sum_exploratory", "J", d["M"], add(PANELS["stored"][:-1]), None),
    ]
    daily = []
    for key, y, printed in (("all", d["active"], 182.5), ("LV", d["act_LV"], 155.9),
                            ("RV", d["act_RV"], 24.8),
                            ("atria", add(("act_LA", "act_RA")), 1.8)):
        area = integral(t, y)
        observed = 86.4*area/t[-1]
        err = observed-printed
        limit = max(.1, .01*printed)
        daily.append(dict(case=key, interval_J=area, observed_kJ_day=observed,
                          frame_kJ_day=86.4*area/duration, table_kJ_day=86.4*area/.8,
                          printed_kJ_day=printed, error_kJ_day=err,
                          within_rounding=int(abs(err) <= .05), limit_kJ_day=limit,
                          within_limit=int(abs(err) <= limit)))
    return balance, daily


def vessels(t, d):
    """Constant R,L imply K(t)=(L/2R) D(t)+b if the drawing shifts the origin."""
    out = []
    for k in VESSELS:
        x, y = d["loss_"+k], d["K_"+k]
        check(min(x) > 0., k+" dissipation")
        q = [math.sqrt(v/(UNIT*R[k])) for v in x]
        mx, my = math.fsum(x)/len(x), math.fsum(y)/len(y)
        slope = math.fsum((a-mx)*(b-my) for a, b in zip(x, y))/math.fsum(
            (a-mx)**2 for a in x)
        offset = my-mx*slope
        rms = math.sqrt(math.fsum((a*slope+offset-b)**2 for a, b in zip(x, y))/len(x))
        out.append(dict(vessel=k, R_table=R[k], L_table=L[k], table_abs_ml=integral(t, q),
                        expected_s=L[k]/(2*R[k]), observed_s=slope, offset_J=offset,
                        fit_rms_J=rms, R_if_table_L=L[k]/(2*slope)))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--input", type=Path, default=ROOT/"figure")
    parser.add_argument("--out", type=Path, default=ROOT/"measurements")
    args = parser.parse_args()
    t, d = grid(args.input)
    axes = read(args.input/"axes.csv")
    duration = float(axes[0]["frame_s"])
    check(all(float(r["frame_s"]) == duration for r in axes) and duration >= t[-1], "frame")
    write(args.out/"traces.csv", compare(t, d, args.trace.resolve()))
    balance, daily = analyze(t, d, duration)
    write(args.out/"balance.csv", balance)
    write(args.out/"daily.csv", daily)
    vessel = vessels(t, d)
    write(args.out/"vessels.csv", vessel)
    flow = [r["table_abs_ml"] for r in vessel]
    rows = [dict(case=name, unit=unit, value=value, target=target, limit=limit,
                 within_limit=int(abs(value-target) <= limit))
            for name, unit, value, target, limit in (
                ("frame_duration", "s", duration, .8, .002),
                ("sample_span", "s", t[-1], .8, .002),
                ("forward_volume_spread", "mL", max(flow)-min(flow), 0., 1.))]
    write(args.out/"consistency.csv", rows)
    for row in [*balance, *daily, *rows]:
        if row["within_limit"] != "":
            print(row["case"], "pass" if row["within_limit"] else "outside")


if __name__ == "__main__":
    main()
