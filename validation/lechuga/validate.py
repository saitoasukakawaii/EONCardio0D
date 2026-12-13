"""Recompute all PH results with the EON CLI. Cross-check using a pressure ODE."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from scipy.integrate import solve_ivp
import yaml
from calibrate import HERE, DATA, objective, observations, traces


def reference(cfg, times):
    """Independent 40-beat integration of RV volume and PA, PC, PV pressure."""
    ra, tv, heart, valve, pa, pc, pv, la = cfg["modules"]
    T = 60/cfg["hr"]
    peak = heart["rise"]
    end = peak + heart["fall"]

    def elastance(t):
        x = t % T
        if x >= end:
            return heart["Ep"]
        fraction = x/peak if x < peak else (end-x)/(end-peak)
        return heart["Ep"] + heart["Ea"]*math.sin(.5*math.pi*fraction)**2

    def rhs(t, y):
        v, a, c, ven = y
        rv = v*elastance(t)
        qt = max(ra["P"]-rv, 0)/tv["R"]
        qp = max(rv-a, 0)/valve["R"]
        qa = (a-c)/pa["R"]
        qc = (c-ven)/pc["R"]
        qv = (ven-la["P"])/pv["R"]
        return qt-qp, (qp-qa)/pa["C"], (qa-qc)/pc["C"], (qc-qv)/pv["C"]

    state = [heart["Vinit"], *((m["Vinit"]-m["V0"])/m["C"] for m in (pa, pc, pv))]
    # Restart each beat at exactly the same phase, retaining the continuous state.
    grid = np.minimum(times, T)
    for beat in range(40):
        sol = solve_ivp(rhs, (0, T), state, method="LSODA", rtol=1e-10, atol=1e-11,
                        max_step=T/120, t_eval=grid if beat == 39 else [T])
        if not sol.success:
            raise RuntimeError(sol.message)
        state = sol.y[:, -1]
    v, a, c, ven = sol.y
    p = v*np.array([elastance(t) for t in grid])
    return dict(P_RV=p, V_RV=v, P_PA=a, P_PC=c, P_PV=ven,
                Q_TV=np.maximum(0, ra["P"]-p)/tv["R"],
                Q_PValve=np.maximum(0, p-a)/valve["R"],
                Q_PA_out=(a-c)/pa["R"], Q_PC_out=(c-ven)/pc["R"],
                Q_PV_out=(ven-la["P"])/pv["R"])


def rmse(residual):
    return np.sqrt(np.mean(residual**2))


def calculate(exe, path, subject, target, temp):
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    result = subprocess.run([exe, path, "--out", temp], stdout=subprocess.PIPE,
                            check=True, text=True)
    summary = json.loads(result.stdout)
    y = np.genfromtxt(Path(temp)/(path.stem+".csv"), delimiter=",", names=True)
    t = y["phase_s"]
    T = 60/DATA[subject][0]
    if (summary["cycles"] != 40 or not summary["converged"] or
            not np.allclose(t, np.arange(1, len(t)+1)*T/len(t), atol=1e-12, rtol=0)):
        raise ValueError("Expected a converged 40th beat, sampled at right endpoints")
    ref = reference(cfg, t)
    drift = summary["volume_max_drift_ml"]
    if not (drift < 1e-7 and min(y["Q_TV"]) >= 0 and min(y["Q_PValve"]) >= 0):
        raise ValueError("Valve or open-system mass balance failure")
    numerical = []
    for name, exact in ref.items():
        err = y[name]-exact
        bound = .1 if name.startswith("Q_") else .001
        numerical.append([subject, name, rmse(err), max(abs(err)), bound, rmse(err) < bound])
    v, p = y["V_RV"], y["P_RV"]
    work = -np.sum((np.roll(p, 1)+p)*.5*(v-np.roll(v, 1)))*133.322e-6
    pv = [max(v), min(v), np.ptp(v), work]
    clinical = observations(subject)
    sim = np.array([y["P_PA"], y["Q_PValve"]])
    J = np.sum(objective(sim, *clinical)**2)
    metrics = [subject, J, summary["beat_error"], drift, summary["boundary_net_ml"]]
    for row, observed in zip(sim, clinical[1]):
        d = np.interp(clinical[0], t/T, row)-observed
        metrics.extend([rmse(d), 1-np.sum(d*d)/np.sum((observed-np.mean(observed))**2)])
    # Reserve published model predictions until after fitting. No shifting,
    # model-derived extrapolation of diastolic zeros or baseline correction.
    for row, (u, published) in zip(sim, traces(subject, "model")):
        rms = rmse(np.interp(u, t/T, row)-published)
        metrics.extend([rms, 100*rms/max(published)])
    for val, key in zip(pv, ["edv_ml", "esv_ml", "sv_ml", "sw_j"]):
        published = float(target[key])
        metrics.extend([val, published, 100*(val/published-1)])
    metrics.extend([np.mean(sim[0]), DATA[subject][3],
                    summary["pulmonic_ml_per_beat"]*.001*DATA[subject][0], DATA[subject][1]])
    if not np.isfinite(metrics).all():
        raise ArithmeticError("Non-finite comparison")
    return metrics, numerical, (t/T, *sim, v, p)


def plot(runs, targets, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(runs), 3, figsize=(12, 10), layout="constrained")
    for axs, (s, (u, pa, q, v, p)) in zip(axes, runs.items()):
        for ax, sim, clinical, model in zip(axs, [pa, q], traces(s, "clinical"), traces(s, "model")):
            ax.plot(*clinical, color="#8596a7", lw=1.6, label="Clinical curve (fit input)")
            ax.plot(u, sim, color="#006d79", lw=2, label="EON refit")
            ax.scatter(*model, edgecolors="#c34216", facecolors="none", s=18, lw=1,
                       zorder=3, label="Published model (withheld)")
            ax.set_xlim(0, 1)
        axs[0].set_ylabel(f"#{s}   /   mmHg")
        axs[1].set_ylabel("mL/s")
        axs[2].plot(v, p, color="#006d79", lw=2)
        for key in ("edv_ml", "esv_ml"):
            axs[2].axvline(float(targets[s][key]), color="#c34216", lw=1.3, ls="--")
        axs[2].set_ylabel("RV pressure (mmHg)")
        for ax in axs:
            ax.spines[["top", "right"]].set_visible(False)
            ax.grid(axis="y", alpha=.18)
    for ax, label in zip(axes[-1], ["Cardiac phase", "Cardiac phase", "RV volume (mL)"]):
        ax.set_xlabel(label)
    for ax, title in zip(axes[0], ["Pulmonary artery pressure", "Pulmonary valve flow",
                                  "RV loop and published ESV / EDV"]):
        ax.set_title(title, weight="bold", pad=10)
    axes[0, 0].legend(fontsize=8, frameon=False, loc="upper right")
    fig.suptitle("EONCardio0D   /   40th beat vs. Lechuga et al. (2026), Figs. 4 and 6", fontsize=15)
    fig.savefig(path, dpi=145)
    plt.close(fig)


def save(path, fields, rows):
    with path.open("w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(fields.split())
        for row in rows:
            out.writerow([f"{x:.9g}" if isinstance(x, float) else x for x in row])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--cases", type=Path, default=HERE/"cases")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with (HERE/"figure6.csv").open() as f:
        targets = {int(r["subject"]): r for r in csv.DictReader(f)}
    metrics, checks, runs = [], [], {}
    with TemporaryDirectory() as tmp:
        for s in DATA:
            row, errors, runs[s] = calculate(args.exe.resolve(), args.cases/f"ph{s}.yaml",
                                             s, targets[s], tmp)
            metrics.append(row)
            checks.extend(errors)
            print(s, "P & Q R2", row[6], row[8], "P & Q vs dashes (%)", row[10], row[12],
                  "PV (%)", *row[15:25:3], flush=True)
    save(args.out/"metrics.csv",
         "subject J_EON cycle_error balance_ml net_ml P_rmse_mmHg P_R2 Q_rmse_mls Q_R2 "
         "dash_P_rmse_mmHg dash_P_pct dash_Q_rmse_mls dash_Q_pct "
         "EDV_ml fig_EDV EDV_error_pct ESV_ml fig_ESV ESV_error_pct SV_ml fig_SV SV_error_pct "
         "SW_J fig_SW SW_error_pct mean_PA_mmHg table_mPAP CO_Lmin table_CO", metrics)
    save(args.out/"independent.csv", "subject channel rmse max_abs rmse_limit passed", checks)
    if args.plot:
        plot(runs, targets, args.out/"comparison.png")
    if not all(row[-1] for row in checks):
        raise SystemExit("Numerical mismatch. See independent.csv")
    print("Numerical checks passed. Literature comparison is reported separately.")
