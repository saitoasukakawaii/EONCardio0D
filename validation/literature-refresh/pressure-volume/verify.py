"""Full-resolution pressure-volume and valve transport checks on fixed cases."""
import argparse
from copy import deepcopy
import csv
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/"validation/literature"))
from sharma_cases import scenarios

JOULE = 133.322e-6


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return yaml.safe_load((ROOT/path).read_text(encoding="utf8"))


def run(exe, directory, cfg, converged=True):
    directory.mkdir()
    source = directory/"run.json"
    source.write_text(json.dumps(cfg, allow_nan=False, indent=2)+"\n", encoding="utf8")
    p = subprocess.run([exe, source, "--out", directory/"out", "--diagnostics", "--pv-work"],
                       capture_output=True, timeout=150)
    require(p.returncode == (0 if converged else 2), (directory, p.stderr.decode(errors="replace")))
    report = json.loads(p.stdout)
    require(report["converged"] == converged and report["cycles"] == cfg["max_cycles"], directory)
    require(0 <= report["volume_max_drift_ml"] < 1e-7, "Blood volume drift")
    csv_path = directory/"out/run.csv"
    with csv_path.open(encoding="utf8", newline="") as f:
        fields = next(csv.reader(f))
    # Fixed examples contain only ASCII identifiers, without quoted numeric fields.
    rows = np.loadtxt(csv_path, delimiter=",", skiprows=1)
    require(rows.shape == (cfg["steps_per_cycle"], len(fields)) and np.isfinite(rows).all(), directory)
    columns = dict(zip(fields, rows.T))
    times = np.arange(1, len(rows)+1)*(60/cfg["hr"])/len(rows)
    require(np.max(abs(times-columns["phase_s"])) < 1e-12, "Sampling grid")
    return report, columns


def audit(report, data, name):
    chamber, = [c for c in report["pressure_volume"]["chambers"] if c["node"] == name]
    p = np.r_[chamber["start_pressure_mmhg"], data["P_"+name]]
    v = np.r_[chamber["start_volume_ml"], data["V_"+name]]
    limits = dict(volume_min_ml=v.min(), volume_max_ml=v.max(), volume_span_ml=np.ptp(v),
                  volume_min_time_s=v.argmin()*report["dt_s"], volume_max_time_s=v.argmax()*report["dt_s"],
                  pressure_min_mmhg=p.min(), pressure_max_mmhg=p.max(),
                  pressure_change_mmhg=p[-1]-p[0], volume_change_ml=v[-1]-v[0])
    for key, target in limits.items():
        require(abs(chamber[key]-target) < 1e-8, (name, key))
    # Integration by parts on the open observed trajectory.
    work = (np.sum(np.diff(p)*(v[:-1]+v[1:])*.5)-p[-1]*v[-1]+p[0]*v[0])*JOULE
    errors = [abs(work-chamber["path_work_j"])]
    if report["converged"]:
        # Shoelace formula on the polygon explicitly including phase zero.
        x, y = v-v.mean(), p-p.mean()
        polygon = .5*np.sum(x*np.roll(y,-1)-y*np.roll(x,-1))*JOULE
        errors += [abs(polygon-chamber["loop_work_j"]),
                   abs(polygon-work-chamber["closure_correction_j"])]
    else:
        require("loop_work_j" not in chamber and "closure_correction_j" not in chamber, "Artificial closure")
    require(all(error < 1e-9 for error in errors), ("Work discrepancy", name, errors))
    return chamber, v, float(max(errors))


def right_heart(exe, out):
    where = Path("validation/lechuga")
    with (ROOT/where/"evidence/metrics.csv").open(encoding="utf8", newline="") as stream:
        baseline = {row["subject"]:row for row in csv.DictReader(stream)}
    results = []
    for subject in ("4", "11", "20", "23"):
        cfg = read(where/"cases"/f"ph{subject}.yaml")
        report, data = run(exe, out/f"ph{subject}", cfg)
        pv, v, error = audit(report, data, "RV")
        ports = pv["two_port"]
        require((ports["inlet"], ports["outlet"]) == ("TV", "PValve"), "RV topology")
        require(abs(ports["residual_ml"]) < 1e-8 and
                abs(ports["outlet_net_ml"]-report["pulmonic_ml_per_beat"]) < 1e-8, "RV balance")
        row = baseline[subject]
        for field, key, limit in (("volume_max_ml","EDV_ml",1e-5), ("volume_min_ml","ESV_ml",1e-5),
                                  ("volume_span_ml","SV_ml",1e-5), ("loop_work_j","SW_J",1e-6)):
            require(abs(pv[field]-float(row[key])) < limit, (subject, key))
        results.append(dict(subject=subject, work_j=pv["loop_work_j"], work_check_j=error,
                            figure_work_j=float(row["fig_SW"]), span_ml=float(np.ptp(v)),
                            figure_span_ml=float(row["fig_SV"]), pulmonic_net_ml=report["pulmonic_ml_per_beat"]))
        print("RV", subject, pv["loop_work_j"], flush=True)
    return results


def valve_balance(report, data, pv, v):
    # X[k] is the integrated flow on [k*dt,(k+1)*dt] for X = a or m.
    a, m = (data["Mean_Q_"+key]*report["dt_s"] for key in ("AV", "MV"))
    perf = {row["branch"]:row for row in report["diagnostics"]["branch_transport"]}
    discrepancies = [abs(np.diff(v)-(m-a)).max(), abs(v[1:]-v[0]-np.cumsum(m-a)).max()]
    for q, key in ((a, "AV"), (m, "MV")):
        flow = perf[key]
        discrepancies.extend([abs(q.sum()-flow["net_ml"]),
                              abs(q.sum()-flow["forward_ml"]+flow["reverse_ml"])])
    high, low = int(np.argmax(v)), int(np.argmin(v))
    require(high != low, "No ventricular excursion")
    i = np.arange(len(a))
    empty = (i >= high) & (i < low) if high < low else (i >= high) | (i < low)
    # Concatenating two observed pieces does not force V(T)=V(0).
    seam = float(v[-1]-v[0]) if high > low else 0.
    mv_term, av_term = float(-m[empty].sum()), float(-a[~empty].sum())
    net = report["AV_ml_per_beat"]
    gap = pv["volume_span_ml"]-net
    native = pv["two_port"]
    require((native["inlet"],native["outlet"]) == ("MV","AV"), "LV topology")
    expected = dict(inlet_term_ml=mv_term, outlet_term_ml=av_term, seam_ml=seam, span_minus_net_ml=gap,
                    inlet_net_ml=m.sum(), outlet_net_ml=a.sum(), residual_ml=0.,
                    inlet_reverse_ml=perf["MV"]["reverse_ml"], outlet_reverse_ml=perf["AV"]["reverse_ml"])
    discrepancies.extend(abs(native[key]-value) for key,value in expected.items())
    discrepancies += [abs(net-a.sum()), abs(gap-mv_term-av_term-seam),
                      abs(pv["volume_span_ml"]-(a[empty]-m[empty]).sum()-seam)]
    require(all(diff < 1e-8 for diff in discrepancies), ("Ventricular inventory", discrepancies))
    return dict(span_ml=pv["volume_span_ml"], aortic_net_ml=net, gap_ml=gap, mv_term_ml=mv_term,
                av_term_ml=av_term, seam_ml=seam, crosses_phase_zero=high > low,
                aortic_reverse_ml=perf["AV"]["reverse_ml"], mitral_reverse_ml=perf["MV"]["reverse_ml"],
                inventory_error_ml=float(max(discrepancies)))

def left_heart(exe, out, smoke):
    cases, rows = [], []
    for family, source in (("table", "examples/sharma.yaml"), ("joint", "examples/joint_sharma.yaml")):
        base = read(source)
        settings = {"H":base, **{key[-2:].upper():v for key,v in scenarios(base)}}
        # S3_P0 holds the original arterial pressure, reducing stored volume.
        settings["S3_P0"] = deepcopy(settings["S3"])
        artery, = [m for m in settings["S3_P0"]["modules"] if m["name"] == "SA"]
        artery["Vinit"] = 100*artery["C"]
        for setting, cfg in settings.items():
            for n in (20000, 40000):
                cases.append((family, setting, dict(cfg, steps_per_cycle=n)))
    for family, setting, cfg in cases[:1] if smoke else cases:
        steps = cfg["steps_per_cycle"]
        report, data = run(exe, out/f"{family}-{setting}-{steps}", cfg)
        pv, v, error = audit(report, data, "LV")
        other = [audit(report, data, key)[2] for key in ("LA", "RA", "RV")]
        balance = valve_balance(report, data, pv, v)
        dp = (data["P_LV"]-data["P_AO"])[data["Q_AV"] > 0].max()
        rows.append(dict(family=family, case=setting, steps=steps, **balance,
                         pulse_pressure_mmhg=float(np.ptp(data["P_AO"])), peak_gradient_mmhg=float(dp),
                         work_j=pv["loop_work_j"], closure_j=pv["closure_correction_j"],
                         work_check_j=max(error,*other), starting_inventory_ml=report["volume_initial_ml"],
                         beat_error=report["beat_error"]))
        print(family, setting, steps, balance["gap_ml"], pv["loop_work_j"], flush=True)
    truncated = dict(read("examples/sharma.yaml"), min_cycles=2, max_cycles=2, tol=1e-12)
    report, data = run(exe, out/"open", truncated, False)
    pv, v, error = audit(report, data, "LV")
    open_row = dict(path_work_j=pv["path_work_j"], work_check_j=error,
                    end_minus_start_ml=pv["volume_change_ml"], **valve_balance(report, data, pv, v))
    return rows, open_row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="One left-heart case, the open path and four RV cases")
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    right = right_heart(exe, args.out)
    left, truncated = left_heart(exe, args.out, args.smoke)
    summary = dict(scope="Numerical diagnostics and fixed-parameter exploration only",
                   smoke=args.smoke, right=right, left=left, truncated=truncated)
    (args.out/"metrics.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
