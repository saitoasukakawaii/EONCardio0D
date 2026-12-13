#!/usr/bin/env python3
"""Audit Sharma Tables 2–7 and separate compliance from initial volume (VAL-01/02/08)."""
import argparse
import csv
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "validation/literature"))
from sharma_cases import scenarios

NODES = "LA LV RA RV AO SA SV PA PAT PV".split()
VALVES = {"AV": ("LV", "AO"), "MV": ("LA", "LV"),
          "TV": ("RA", "RV"), "PValve": ("RV", "PA")}
# Table 1 (SV and PP), Fig. 3 and section 3.2 (approximate peak gradients).
PAPER = {"S1": (76.16, 36.28, 50), "S2": (62.79, 35.07, 35), "S3": (60.98, 40.64, 30)}
OUTPUTS = ("SV_net_mL", "PP_AO_mmHg", "dP_peak_mmHg")


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def parts(cfg):
    return {m["name"]: m for m in cfg["modules"]}


def audit(cfg):
    """Independent transcription, including conversions to model input fields."""
    m = parts(cfg)
    rows = []

    def check(source, name, key, expected, actual):
        same = (actual == expected if isinstance(expected, str)
                else math.isclose(expected, actual, abs_tol=1e-12, rel_tol=1e-12))
        rows.append(dict(source=source, module=name, field=key, expected=expected,
                         actual=actual, match=same))

    check("Fig2", "clock", "RR_s", 1.0, 60 / cfg["hr"])
    check("S3-S4", "network", "module_count", 14, len(cfg["modules"]))
    for name, v, v0, low, high in (("LA", 60, 4, .15, .25), ("LV", 130, 5, .07, 2.5),
                                   ("RA", 39, 4, .15, .25), ("RV", 110, 10, .07, 1.15)):
        x = m[name]
        check("S3", name, "type", "Chamber", x["type"])
        check("T2", name, "Vinit", v, x["Vinit"])
        for k, target in (("V0", v0), ("Pext", 1), ("Ep", low)):
            check("T3", name, k, target, x[k])
        check("T3", name, "Emax", high, x["Ep"] + x["Ea"])
        check("S3", name, "activation", "cosine", x["activation"])
        timing = (.875, .0625, .0625) if name.endswith("A") else (0, .30, .15)
        for k, target in zip(("start", "rise", "fall"), timing):
            check("T7", name, k, target, x[k])
    for name, (up, down) in VALVES.items():
        semilunar = name in ("AV", "PValve")
        for key, target in (("type", "Leaflet"), ("from", up), ("to", down)):
            check("S3", name, key, target, m[name][key])
        check("T3", name, "CQ", 350 if semilunar else 400, m[name]["CQ"])
        for key, target in (("Kp", 5500), ("Kf", 50), ("Kb", 2),
                            ("Kv", 7 if semilunar else 3.5), ("max_deg", 75), ("ref_deg", 75)):
            source = "T6_choice" if (key, name) == ("Kv", "AV") else "T6"
            check(source, name, key, target, m[name][key])
    vessels = [("AO", "SA", .08, .003, .000062, 100),
               ("SA", "SV", 1.6, .05 + .5 + .52, .0017, 100),
               ("SV", "RA", 20.5, .075, 0, 10),
               ("PA", "PAT", .18, .002, .000052, 20),
               ("PAT", "PV", 3.8, .01 + .05 + .07, .0017, 20),
               ("PV", "LA", 20.5, .006, 0, 10)]
    for i, (name, down, c, r, inertance, p) in enumerate(vessels):
        x = m[name]
        for k, expected in (("type", "RCL" if inertance else "RC"), ("from", name),
                            ("to", down), ("C", c), ("R", r), ("L", inertance)):
            check("T4" if i < 3 else "T5", name, k, expected, x.get(k, 0))
        check("T2", name, "Vinit", p * c, x["Vinit"])
        check("T2", name, "Pinit", p, (x["Vinit"] - x.get("V0", 0))/x["C"] + x.get("Pext", 0))
        if inertance:
            check("T2", name, "Qinit", 0, x.get("Qinit", 0))
    check("T2-T5", "network", "initial_mL", 996.6, sum(m[n]["Vinit"] for n in NODES))
    return rows


def experiments(healthy):
    """No parameter search. Reuse existing cases, then vary one assumption at a time."""
    cases = dict(scenarios(healthy))
    s2, s3 = cases["sharma_s2"], cases["sharma_s3"]
    yield "H", "", healthy
    for i in range(1, 4):
        yield f"S{i}", "H" if i == 1 else f"S{i-1}", cases[f"sharma_s{i}"]

    # The two interpretations of Table 6 and the missing pressure offset in main Eq. 5.
    alternate = deepcopy(healthy)
    parts(alternate)["AV"]["Kv"] = 3.5
    yield "H_Kv35", "H", alternate
    alternate = deepcopy(healthy)
    for name in NODES[:4]:
        parts(alternate)[name]["Pext"] = 0
    yield "H_Pun0", "H", alternate

    # Preserve Psat(0). Optionally put the released SA volume into systemic veins.
    for transfer in (False, True):
        alternate = deepcopy(s3)
        sa, sv = (parts(alternate)[n] for n in ("SA", "SV"))
        initial = parts(s2)["SA"]
        new_v = initial["Vinit"] / initial["C"] * sa["C"]
        if transfer:
            sv["Vinit"] += sa["Vinit"] - new_v
        sa["Vinit"] = new_v
        yield "S3_transfer" if transfer else "S3_P0", "S2", alternate

    # The paper does not give SD values or adjacent angle levels. Use fixed +/-5%.
    for base, cfg in (("S2", s2), ("S3", s3)):
        for node, k in (("AV", "max_deg"), ("LV", "Ep"), ("SA", "C")):
            for sign in (-1, 1):
                alternate = deepcopy(cfg)
                x = parts(alternate)[node]
                old = x[k]
                x[k] *= 1 + sign * .05
                if node == "LV":
                    x["Ea"] += old - x[k]  # Hold Emax fixed.
                yield f"{base}_{k}_{'plus' if sign > 0 else 'minus'}", base, alternate


def simulate(eon, work, name, cfg):
    inp = work / (name + ".yaml")
    inp.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    proc = subprocess.run([eon, inp, "--out", work], capture_output=True, text=True)
    if proc.returncode not in (0, 2):
        raise RuntimeError(f"{name}: {proc.stderr}")
    report = json.loads(proc.stdout)
    m = parts(cfg)
    sa, av = m["SA"], m["AV"]
    fields = ["phase_s", "P_AO", "P_SA", "P_LV", "Q_AV", "Q_MV", "Mean_Q_AV",
              "Theta_rad_AV"] + ["V_" + n for n in NODES]
    data = {k: [] for k in fields}
    with (work / (name + ".csv")).open(newline="") as f:
        for row in csv.DictReader(f):
            for k in data:
                data[k].append(float(row[k]))
    n = len(data["phase_s"])
    dt = report["dt_s"]
    if not math.isclose(n * dt, 1) or report["cycles"] != 30:
        raise ValueError(f"{name}: expected 30 one-second beats")
    q = data["Q_AV"]
    dp = [lv - ao for lv, ao in zip(data["P_LV"], data["P_AO"])]
    peak = max((i for i in range(n) if q[i] > 0), key=dp.__getitem__)
    theta = data["Theta_rad_AV"][peak]
    ar = ((1 - math.cos(theta)) / (1 - math.cos(math.radians(av["ref_deg"]))))**2
    mean_v = {k: math.fsum(data["V_" + k]) / n for k in NODES}
    sv = math.fsum(data["Mean_Q_AV"]) * dt
    if not math.isclose(sv, report["AV_ml_per_beat"], abs_tol=1e-9):
        raise ValueError(f"{name}: inconsistent AV integration")
    if not math.isclose(math.fsum(mean_v.values()), report["volume_initial_ml"], abs_tol=1e-7):
        raise ValueError(f"{name}: inconsistent initial and mean storage")

    def span(channel):
        return max(data[channel]) - min(data[channel])

    def plateau(lo, hi):
        closed = [v for t, v, a, b in zip(data["phase_s"], data["V_LV"], q, data["Q_MV"])
                  if lo < t < hi and a == b == 0]
        return math.fsum(closed) / len(closed) if closed else ""

    return dict(case=name, periodic=report["converged"], beat_error=report["beat_error"],
                max_drift_mL=report["volume_max_drift_ml"], initial_mL=report["volume_initial_ml"],
                P_SA0_mmHg=sa["Vinit"]/sa["C"], P_SV0_mmHg=m["SV"]["Vinit"]/m["SV"]["C"],
                C_SA=sa["C"], E_LV_min=m["LV"]["Ep"], E_LV_max=m["LV"]["Ep"] + m["LV"]["Ea"],
                stop_deg=av["max_deg"], Kv_AV=av["Kv"], P_un=m["LV"]["Pext"],
                SV_net_mL=sv, SV_fwd_mL=report["AV_forward_ml_per_beat"],
                SV_rev_mL=report["AV_reverse_ml_per_beat"], LV_range_mL=span("V_LV"),
                LV_iso_contraction_mL=plateau(0, .15), LV_iso_relaxation_mL=plateau(.26, .55),
                PP_AO_mmHg=span("P_AO"), PP_SA_mmHg=span("P_SA"), SA_swing_mL=span("V_SA"),
                P_LA_mean_mmHg=report["P_LA_mean_mmHg"], P_LV_max_mmHg=max(data["P_LV"]),
                Q_AV_max_mLs=max(q), Q_AV_min_mLs=min(q), dP_peak_mmHg=dp[peak],
                at_peak_s=data["phase_s"][peak], at_peak_Q_mLs=q[peak],
                at_peak_theta_deg=math.degrees(theta), at_peak_AR=ar,
                dP_from_flow_mmHg=(q[peak]/(av["CQ"] * ar))**2,
                **{"mean_V_" + k + "_mL": v for k, v in mean_v.items()})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--eon", type=Path, default=ROOT / "build/eon-cardio0d")
    cli.add_argument("--out", type=Path, default=ROOT / "results/val")
    args = cli.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    healthy = yaml.safe_load((ROOT / "examples/sharma.yaml").read_text(encoding="utf-8"))
    inputs = audit(healthy)
    write_csv(args.out / "sharma_parameters.csv", inputs)
    if not all(r["match"] for r in inputs):
        raise ValueError("Healthy inputs changed. Inspect sharma_parameters.csv.")
    rows, differences = {}, []
    with TemporaryDirectory(dir=args.out) as tmp:
        for name, base, cfg in experiments(healthy):
            row = simulate(args.eon.resolve(), Path(tmp), name, cfg)
            rows[name] = row
            if not base:
                continue
            for i, metric in enumerate(OUTPUTS):
                delta = row[metric] - rows[base][metric]
                target = PAPER[name][i] if name in PAPER else None
                ref_delta = target - PAPER[base][i] if base in PAPER and name in PAPER else None
                differences.append(dict(case=name, baseline=base, metric=metric,
                                        periodic_pair=row["periodic"] and rows[base]["periodic"],
                                        value=row[metric], change=delta,
                                        change_pct=100 * delta / rows[base][metric],
                                        paper_value=target, paper_change=ref_delta,
                                        same_direction=delta * ref_delta > 0 if ref_delta is not None else ""))
    write_csv(args.out / "sharma_cases.csv", list(rows.values()))
    write_csv(args.out / "sharma_deltas.csv", differences)
    print(f"{len(inputs)} inputs, {len(rows)} cases. S3 minus S2, signed changes")
    for d in differences:
        if d["case"] in ("S3", "S3_P0", "S3_transfer"):
            print(f'{d["case"]:14} {d["metric"]:15} {d["change"]:+.6g}')
    pending = [k for k, row in rows.items() if not row["periodic"]]
    if pending:
        raise RuntimeError(f"Nonperiodic results are marked in the tables: {pending}")


if __name__ == "__main__":
    main()
