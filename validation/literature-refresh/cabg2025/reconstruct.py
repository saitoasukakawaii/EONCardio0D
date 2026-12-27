"""Conditional free-wall coronary loop. See protocol.md for interpretation limits."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import tempfile

from common import ROOT, T, LEVELS, check, curve, integral, read, save_case, within, write
from loop import Assumptions, LAYERS, calibrate, loss, model, solve
from metrics import KEYS, phases

STEPS = {0: 1780, 50: 1780, 75: 3560, 90: 35600}
PRIMARY = Assumptions()
FIXED = Assumptions(fixed=True)


def discrepancy(t, y, target):
    # Exact integral of the squared difference of two linear splines.
    a, b = target
    x = sorted(set(a).union(u for u in t if u <= a[-1]))
    z = [within(t, y, u)-within(a, b, u) for u in x]
    sq = math.fsum((r-l)*(v*v+v*w+w*w)/3 for l, r, v, w in zip(x, x[1:], z, z[1:]))
    rms = math.sqrt(sq/x[-1])
    return rms, rms/(max(b)-min(b))


def residuals(t, q, target, split):
    """L2 decomposition and signed bias on the shared observation window.

    Both signals are continuous linear interpolants. The split is an
    inserted knot. The three MSE terms describe the error algebraically.
    """
    a, b = target
    duration = a[-1]
    check(0. == t[0] == a[0] < split < duration <= t[-1], "residual support")
    x = sorted({*a, split, *(s for s in t if s < duration)})
    i = x.index(split)
    native = [within(t, q, s) for s in x]
    source = [within(a, b, s) for s in x]
    gap = [u-v for u, v in zip(native, source)]

    def square(time, y):
        return math.fsum((r-l)*(u*u+u*v+v*v)/3
                         for l, r, u, v in zip(time, time[1:], y, y[1:]))

    def centered(y):
        mean = integral(x, y)/duration
        dev = math.sqrt(square(x, [v-mean for v in y])/duration)
        check(dev > 0., "constant residual input")
        return mean, dev, [(v-mean)/dev for v in y]

    mu, su, nu = centered(native)
    mv, sv, nv = centered(source)
    mse = square(x, gap)/duration
    check(mse > 0., "identical comparison curves")
    bias, amplitude = (mu-mv)**2, (su-sv)**2
    decorrelation = su*sv*square(x, [u-v for u, v in zip(nu, nv)])/duration
    check(math.isclose(bias+amplitude+decorrelation, mse, rel_tol=1.e-10),
          "error decomposition")
    peak = max(range(len(x)), key=lambda j: abs(gap[j]))
    return dict(support_s=duration, split_s=split, target_ml_s=mv, model_ml_s=mu,
                bias_ml_s=mu-mv, rms_ml_s=math.sqrt(mse),
                bias_fraction=bias/mse, sd_fraction=amplitude/mse,
                shape_fraction=decorrelation/mse,
                systole_fraction=square(x[:i+1], gap[:i+1])/(duration*mse),
                systole_ml=integral(x[:i+1], gap[:i+1]),
                diastole_ml=integral(x[i:], gap[i:]),
                peak_time_s=x[peak], peak_gap_ml_s=gap[peak])


def comparison(trace, label, level, n, out, flux, wave, hyp, split):
    t, p, q = (wave[k] for k in ("phase_s", "P_AO", "Q_Zpa"))
    paper = curve(ROOT/f"figure/zero_{level}.csv")
    mean = integral(*paper)/paper[0][-1]
    rms, nrms = discrepancy(t, q, paper)
    prms, pnorm = discrepancy(t, p, curve(ROOT/"figure/pressure_zero.csv"))
    analysis, delta = phases(trace, t, p, q, split)
    qmean = flux["Zpa"]
    e = out["energy"]
    check(e["max_stage_error_w"] < 1.e-9 and abs(e["accounted_error_j"]) < 1.e-7,
          "stage energy balance")
    check(abs(qmean-flux["Zpv"]) < 1.e-5, "coronary mass balance")
    r, k, l = loss(level, hyp)
    row = dict(scenario=label, reduction=level, n=n, cycles=out["cycles"],
               beat_error=out["beat_error"], worst=out["beat_error_channel"],
               drift_ml=out["volume_max_drift_ml"], r_including_zpa=r, k=k, l=l,
               co_ml_s=flux["AV"], arterial_ml_s=qmean, venous_ml_s=flux["Zpv"],
               epi_ml_s=flux["Epi.in"], middle_ml_s=flux["Middle.in"], endo_ml_s=flux["Endo.in"],
               fraction=qmean/flux["AV"], endo_epi=flux["Endo.in"]/flux["Epi.in"],
               q_min=min(q), q_max=max(q), p_min=min(p), p_max=max(p), p_mean=integral(t, p)/T,
               fig13_ml_s=mean, mean_error=qmean/mean-1, q_rms=rms, q_normalized_rms=nrms,
               mean_match=int(abs(qmean/mean-1) <= .10), shape_match=int(nrms <= .10),
               p_rms=prms if level == 0 else "", p_normalized_rms=pnorm if level == 0 else "",
               p_match=int(pnorm <= .1) if level == 0 else "", tissue_work_j=e["external_j"],
               graft_loss_j=next(b["hydraulic_loss_j"] for b in e["branches"] if b["branch"] == "Zpa"),
               stage_error_w=e["max_stage_error_w"], energy_error_j=e["balance_error_j"],
               phase_error=delta, **{k: analysis[k] for k in KEYS})
    print(f"{label:8s} {level:2d}%, n={n:5d}, beats={row['cycles']:3d}, "
          f"Q={qmean:.6f}, rel={row['mean_error']:.3%}, rms/span={nrms:.3%}, "
          f"endo/epi={row['endo_epi']:.4f}", flush=True)
    return row


def samples(wave, dest):
    fields = ["phase_s", "P_AO", "P_SV", "P_LV", "Q_AV", "Q_Zpa", "P_PenA", "P_PenV",
              *(f"Q_{k}.mid" for k in LAYERS)]
    n = len(wave["phase_s"])-1
    check(n % 890 == 0, "uniform sample grid")
    write(dest, ({k: wave[k][i] for k in fields} for i in range(0, n+1, n//890)))


def grid_gap(coarse, fine, level):
    rows = []
    for key in coarse:
        check(len(fine[key]) == 2*len(coarse[key])-1, "grid lengths")
        d = [abs(x-y) for x, y in zip(coarse[key], fine[key][::2])]
        rows.append(dict(reduction=level, channel=key, maximum=max(d),
                         rms=math.sqrt(math.fsum(v*v for v in d)/len(d))))
    return rows


def previous(exe, temp, cfg, folder, final):
    cfg = dict(cfg, max_cycles=120)
    case = save_case(temp, "short", cfg)
    proc = subprocess.run([exe, case, "--out", temp/"out", "--diagnostics"],
                          text=True, capture_output=True, timeout=240)
    check(proc.returncode == 2, "expected cycle-limit result")
    data = json.loads(proc.stdout)
    q = next(b["net_ml"]/T for b in data["diagnostics"]["branch_transport"] if b["branch"] == "Zpa")
    write(folder/"short.csv", [dict(reduction=90, n=cfg["steps_per_cycle"], cycles=data["cycles"],
          beat_error=data["beat_error"], worst=data["beat_error_channel"], q_ml_s=q,
          final_q_ml_s=final, delta_ml_s=q-final, exit_code=proc.returncode)])


def execute(exe, trace, folder):
    splits = {int(r["reduction"]): float(r["split_s"]) for r in read(ROOT/"figure/q_axes.csv")
              if r["panel"] == "zero"}
    history, archive, gaps, errors = [], [], [], []
    with tempfile.TemporaryDirectory() as name:
        temp = Path(name)
        for label, hyp in (("primary", PRIMARY), ("fixed", FIXED)):
            rm = calibrate(exe, temp, hyp, history, label)
            for level in LEVELS:
                n = STEPS[level]
                cfg = model(level, rm, hyp, n)
                if label == "fixed" and level == 90:
                    # The first run stopped when a layer volume lost its
                    # physical domain. Retain that observation at both grids.
                    save_case(folder/"cases", "fixed_90", cfg)
                    records = []
                    for count in (n, 2*n):
                        case = save_case(temp, "fixed", dict(cfg, steps_per_cycle=count))
                        result = subprocess.run([exe, case, "--out", temp/"out"], text=True,
                                                capture_output=True, timeout=240)
                        check(result.returncode == 1 and "Nonpositive effective volume in Endo"
                              in result.stderr, "unexpected fixed-resistance outcome")
                        records.append(dict(scenario=label, reduction=level, n=count,
                                            exit_code=result.returncode, reason=result.stderr.strip()))
                    write(folder/"rejected.csv", records)
                    continue
                coarse = solve(exe, temp, cfg)
                if label == "primary":
                    row = comparison(trace, "coarse", level, n, *coarse, hyp, splits[level])
                    archive.append(row)
                    if level == 90:
                        previous(exe, temp, cfg, folder, row["arterial_ml_s"])
                    n *= 2
                    cfg["steps_per_cycle"] = n
                    fine = solve(exe, temp, cfg)
                    gaps.extend(grid_gap(coarse[2], fine[2], level))
                    save_case(folder/"cases", f"level_{level}", cfg)
                else:
                    fine = coarse
                archive.append(comparison(trace, label, level, n, *fine, hyp, splits[level]))
                detail = residuals(fine[2]["phase_s"], fine[2]["Q_Zpa"],
                                   curve(ROOT/f"figure/zero_{level}.csv"), splits[level])
                check(abs(detail["rms_ml_s"]-archive[-1]["q_rms"]) < 1.e-11, "shared RMS")
                errors.append(dict(scenario=label, reduction=level, **detail))
                samples(fine[2], folder/"wave"/f"{label}_{level}.csv")
                write(folder/"iterations.csv", history)
                write(folder/"summary.csv", archive)
    write(folder/"grid.csv", gaps)
    write(folder/"residuals.csv", errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT/"loop")
    args = parser.parse_args()
    (args.out/"cases").mkdir(parents=True, exist_ok=True)
    execute(args.exe.resolve(), args.trace.resolve(), args.out)


if __name__ == "__main__":
    main()
