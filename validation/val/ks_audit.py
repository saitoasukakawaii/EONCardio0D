#!/usr/bin/env python3
"""Reconcile the KS equations, inputs and pressure/KG sensitivities, without fitting."""
import argparse
import copy
import csv
import json
import math
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PA = 133.322
SOURCES = ("simple", "full")
VALVES = {"AV": ("LV", "AO", 350), "MV": ("LA", "LV", 400),
          "PValve": ("RV", "PA", 350), "TV": ("RA", "RV", 400)}
# Table 2 R values, plus initial pressures from Sharma supplementary Table 2
BEDS = {"AO": ("SA", .08, .003, .000062, 100),
        "SA": ("SV", 1.6, .05 + .50 + .52, .0017, 100),
        "SV": ("RA", 20.5, .075, 0, 10),
        "PA": ("PAT", .18, .002, .000052, 20),
        "PAT": ("PV", 3.8, .01 + .05 + .25, .0017, 20),
        "PV": ("LA", 20.5, .006, 0, 10)}
TARGET = {"simple": (117.4, 920.8, 744.6, 695.5, 665.5),
          "full": (102.7, 1183.6, 851.4, 879.4, 911.4)}


def modules(cfg):
    return {m["name"]: m for m in cfg["modules"]}


def audit_config(cfg, kind):
    """Reconstruct expected inputs separately from the simulation configuration."""
    full = kind == "full"
    expected = {"solver": dict(hr=60, integrator="rk4", steps_per_cycle=10000,
                               min_cycles=11, max_cycles=11)}
    for name, v0, vi, emax in [("LA", 4, 60, .25), ("LV", 5, 130, 2.5),
                               ("RA", 4, 39, .25), ("RV", 10, 110, 1.15)]:
        atrium = name.endswith("A")
        ep = .15 if atrium else .10
        expected[name] = dict(type="Chamber", V0=v0, Vinit=vi, Pext=1, Ep=ep,
                              Ea=0 if atrium and not full else emax-ep,
                              activation="cosine", start=.92 if atrium else 0,
                              rise=.045 if atrium else .30, fall=.045 if atrium else .15)
    for name, (src, dst, cq) in VALVES.items():
        m = {"type": "Leaflet" if full else "Orifice", "from": src, "to": dst, "CQ": cq}
        if full:
            m.update(Kp=5500, Kf=50, Kb=0, Kv=0, max_deg=75, ref_deg=75)
        expected[name] = m
    for name, (dst, c, r, l, pressure) in BEDS.items():
        m = {"type": "RCL" if l else "RC", "from": name, "to": dst,
             "C": c, "R": r, "Vinit": pressure*c}
        if l:
            m.update(L=l, Qinit=0)
        expected[name] = m
    if full:
        for side in ("Left", "Right"):
            expected[side] = dict(type="Diaphragm", atrium=side[0]+"A", ventricle=side[0]+"V",
                                  area=.00047, mass=.0004, Ke=9000, Kf=.0004, Ksta=2.5, Kstv=20)
    actual = modules(cfg)
    actual["solver"] = cfg
    if set(expected) != set(actual) or len(cfg["modules"]) != len(expected)-1:
        raise ValueError(f"{kind}: unexpected network topology")
    for name, spec in expected.items():
        if name != "solver":
            extra = set(actual[name]) - set(spec) - {"name"}
            if extra:
                raise ValueError(f"{kind}.{name}: unreviewed fields {sorted(extra)}")
        for key, reference in spec.items():
            value = actual[name].get(key)
            ok = (value == reference if isinstance(reference, str) else
                  type(value) in (int, float) and math.isclose(value, reference, abs_tol=1e-13, rel_tol=1e-13))
            origin = "KS Tables 1-5"
            if key in {"Vinit", "Qinit"}:
                origin = "Sharma supplement Table 2"
            elif key in {"max_deg", "ref_deg"}:
                origin = "KS Fig. 11 estimate"
            elif key in {"type", "from", "to", "atrium", "ventricle"}:
                origin = "KS Fig. 5 and Eqs. 1-23"
            elif key in {"Kb", "Kv"}:
                origin = "omitted in KS Eq. 17"
            elif key in {"min_cycles", "max_cycles", "integrator"} or (key == "Ea" and value == 0):
                origin = "KS Section 3"
            yield dict(model=kind, module=name, field=key, expected=reference,
                       configured=value, source=origin, match=ok)


def variants(base, kind):
    yield "baseline", base
    for label in ("finer", "extended", "redistribute", "volume_minus10", "volume_plus10",
                  "offset_only", "venous_C", "systemic_R_plus10", "systemic_C_minus10",
                  "diastolic_E", "pulmonary_R", "E_and_R"):
        cfg = copy.deepcopy(base)
        m = modules(cfg)
        if label == "finer":
            cfg["steps_per_cycle"] *= 2
        elif label == "extended":
            cfg["max_cycles"] = 60
        elif label == "redistribute":
            m["LV"]["Vinit"] -= 20
            m["SV"]["Vinit"] += 20
        elif label.startswith("volume_"):
            scale = 1.1 if label == "volume_plus10" else .9
            for node in m.values():
                if "Vinit" in node:
                    node["Vinit"] *= scale
        elif label == "offset_only":
            for name, amount in (("SV", 500), ("PV", 400)):
                m[name]["V0"] = amount
                m[name]["Vinit"] += amount
        elif label == "venous_C":
            for name in ("SV", "PV"):
                m[name]["C"] += 1.5
        elif label == "systemic_R_plus10":
            m["SA"]["R"] *= 1.1
        elif label == "systemic_C_minus10":
            m["SA"]["C"] *= .9
        else:
            # These are isolated substitutions from Sharma Tables 3 and 5.
            if label in ("diastolic_E", "E_and_R"):
                for name in ("LV", "RV"):
                    m[name]["Ep"] = .07
                    m[name]["Ea"] += .03
            if label in ("pulmonary_R", "E_and_R"):
                m["PAT"]["R"] = .01 + .05 + .07
        yield label, cfg
    if kind == "full":
        cfg = copy.deepcopy(base)
        cfg["modules"] = [m for m in cfg["modules"] if m["type"] != "Diaphragm"]
        yield "no_KG", cfg
        for label in ("raw_mmHg", "mass_normalized", "normalized_raw_mmHg"):
            cfg = copy.deepcopy(base)
            for d in cfg["modules"]:
                if d["type"] != "Diaphragm":
                    continue
                # Re-express each hypothesis with the existing C++ pressure term.
                # Do not change A, which also controls the swept volume.
                if "normalized" in label:
                    for key in ("Ke", "Kf", "Ksta", "Kstv"):
                        d[key] *= d["mass"]
                if label.endswith("raw_mmHg"):
                    for key in ("mass", "Ke", "Kf", "Ksta", "Kstv"):
                        d[key] *= PA
            yield label, cfg


def read_wave(path, n):
    with path.open(encoding="utf-8", newline="") as f:
        it = csv.reader(f)
        names = next(it)
        signals = {name: [] for name in names}
        for i, line in enumerate(it, 1):
            row = list(map(float, line))
            if len(row) != len(names) or not all(map(math.isfinite, row)):
                raise ValueError(f"{path}: invalid row {i}")
            for k, v in zip(names, row):
                signals[k].append(v)
    phase = signals["phase_s"]
    if (len(phase) != n or len(signals) != len(names)
            or any(abs(t - i/n) > 1e-12 for i, t in enumerate(phase, 1))):
        raise ValueError(f"{path}: unexpected waveform grid")
    return signals


def residuals(w, kind):
    """Pointwise constitutive laws and discrete balances, excluding t=0 (not saved)."""
    full = kind == "full"
    n = len(w["phase_s"])
    errors = {}
    links = {"LV": ("MV", "AV"), "LA": ("PV", "MV"), "RA": ("SV", "TV"),
             "RV": ("TV", "PValve"), "AO": ("AV", "AO"), "SA": ("AO", "SA"),
             "SV": ("SA", "SV"), "PA": ("PValve", "PA"), "PAT": ("PA", "PAT"),
             "PV": ("PAT", "PV")}

    def track(channel, err):
        errors[channel] = max(errors.get(channel, 0), abs(err))

    for i, t in enumerate(w["phase_s"]):
        for name, (inlet, outlet) in links.items():
            if i:
                delta = w["V_"+name][i] - w["V_"+name][i-1]
                through = (w["Mean_Q_"+inlet][i] - w["Mean_Q_"+outlet][i]) / n
                if full and name in ("LA", "LV", "RA", "RV"):
                    x = w["KG_m_Left" if name[0] == "L" else "KG_m_Right"]
                    through += (470 if name[1] == "V" else -470) * (x[i] - x[i-1])
                track("volume_balance_ml", delta - through)
        # Pressure laws and activation are reconstructed independently of the input.
        a = (t - .92) % 1
        ea = .15 + (.05*(1-math.cos(2*math.pi*a/.09)) if full and a < .09 else 0)
        ev = ((1-math.cos(math.pi*t/.30))/2 if t < .30 else
              (1+math.cos(math.pi*(t-.30)/.15))/2 if t < .45 else 0)
        for name, e, v0 in [("LV", .1+2.4*ev, 5), ("RV", .1+1.05*ev, 10),
                            ("LA", ea, 4), ("RA", ea, 4)]:
            track("chamber_pressure_mmHg", w["P_"+name][i] - 1 - e*(w["V_"+name][i]-v0))
        for name, (src, dst, cq) in VALVES.items():
            dp = w["P_"+src][i] - w["P_"+dst][i]
            q = cq * math.sqrt(max(0, dp))
            if full:
                angle = w["Theta_rad_"+name][i]
                stop = math.radians(75)
                track("stop_violation_rad", max(0, -angle, angle-stop))
                ar = ((1-math.cos(angle))/(1-math.cos(stop)))**2
                q = cq * ar * math.copysign(math.sqrt(abs(dp)), dp)
            track("valve_law_ml_s", w["Q_"+name][i] - q)
        for name, (dst, c, r, l, _) in BEDS.items():
            p, downstream, q = w["P_"+name], w["P_"+dst], w["Q_"+name]
            track("vascular_storage_ml", w["V_"+name][i] - p[i]*c)
            if not l:
                track("vein_pressure_mmHg", p[i] - downstream[i] - r*q[i])
            elif i:
                # Trapezoidal reconstruction of pressure forcing is approximate.
                drop = (p[i]+p[i-1]-downstream[i]-downstream[i-1])/2
                mismatch = l*n*(q[i]-q[i-1]) + r*w["Mean_Q_"+name][i] - drop
                track("momentum_trapezoid_"+name+"_mmHg", mismatch)
                if name in ("SA", "PAT"):
                    sinus = w["P_AO" if name == "SA" else "P_PA"]
                    alternate = mismatch + (p[i]+p[i-1]-sinus[i]-sinus[i-1])/2
                    track("printed_Eq21_"+name+"_mmHg", alternate)
    for k, v in errors.items():
        if not k.startswith(("momentum_", "printed_")) and v > 1e-8:
            raise ValueError(f"{kind} violates {k}: {v}")
    return errors


def run(eon, out, cfg, kind, label, diagnostics):
    name = "ks_" + kind + "_" + label
    case = out / "inputs" / (name + ".yaml")
    case.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    row = dict(model=kind, scenario=label)
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run([str(eon), str(case), "--out", tmp], text=True,
                                capture_output=True, timeout=180)
        if result.returncode not in (0, 2):
            # Only a physical/numerical state rejection is an admissible outcome
            # for the explicitly ambiguous normalized KG hypotheses.
            if (label in ("mass_normalized", "normalized_raw_mmHg")
                    and result.returncode == 1 and "Invalid RK4 state" in result.stderr):
                return dict(row, status="invalid_state", reason=result.stderr.strip())
            raise RuntimeError(f"{name}: {result.stderr}")
        meta = json.loads((Path(tmp)/(name+".json")).read_text(encoding="utf-8"))
        w = read_wave(Path(tmp)/(name+".csv"), cfg["steps_per_cycle"])
    if (meta["converged"] != (result.returncode == 0)
            or not cfg["min_cycles"] <= meta["cycles"] <= cfg["max_cycles"]
            or (label == "extended" and not meta["converged"])):
        raise ValueError(f"{name}: unexpected solver status")
    init = sum(m.get("Vinit", 0) for m in cfg["modules"])
    if (abs(meta["volume_initial_ml"]-init) > 1e-8
            or not 0 <= meta["volume_max_drift_ml"] <= 1e-7):
        raise ValueError(f"{name}: failed volume conservation")
    if label == "baseline":
        diagnostics["equation_residuals"][kind] = residuals(w, kind)
    if abs(math.fsum(w["Mean_Q_AV"]) * meta["dt_s"] - meta["AV_ml_per_beat"]) > 1e-8:
        raise ValueError(f"{name}: inconsistent net AV volume")
    lv = w["P_LV"]
    j = lv.index(max(lv))
    row.update(status="periodic" if meta["converged"] else "cycle_limit",
               cycle=meta["cycles"], dt_s=meta["dt_s"], beat_error=meta["beat_error"],
               initial_ml=init, drift_ml=meta["volume_max_drift_ml"],
               LV_peak_mmHg=lv[j], LV_error_mmHg=lv[j]-TARGET[kind][0],
               LV_peak_phase_s=w["phase_s"][j], LV_at_peak_ml=w["V_LV"][j],
               LV_min_ml=min(w["V_LV"]), LV_max_ml=max(w["V_LV"]),
               AO_min_mmHg=min(w["P_AO"]), AO_max_mmHg=max(w["P_AO"]),
               PA_min_mmHg=min(w["P_PA"]), PA_max_mmHg=max(w["P_PA"]),
               net_AV_ml=meta["AV_ml_per_beat"], reverse_AV_ml=meta["AV_reverse_ml_per_beat"],
               CO_L_min=meta["CO_L_min"])
    for node in ("AO", "SV", "PA", "PV", "LA", "RA"):
        row[node+"_mean_mmHg"] = math.fsum(w["P_"+node])/len(lv)
    for k, name in enumerate(VALVES, 1):
        row[name+"_peak_ml_s"] = max(w["Q_"+name])
        row[name+"_error_ml_s"] = row[name+"_peak_ml_s"] - TARGET[kind][k]
    for side in ("Left", "Right"):
        if "KG_m_"+side in w:
            x = w["KG_m_"+side]
            row[side+"_min_mm"] = min(x)*1000
            row[side+"_max_mm"] = max(x)*1000
            row[side+"_sweep_span_ml"] = (max(x)-min(x))*470
    return row


def write_csv(path, rows):
    columns = dict.fromkeys(k for row in rows for k in row)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eon", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    (out/"inputs").mkdir(parents=True, exist_ok=True)
    base = {kind: yaml.safe_load((ROOT/"examples"/f"ks_{kind}.yaml").read_text(encoding="utf-8"))
            for kind in SOURCES}
    checks = [entry for k in SOURCES for entry in audit_config(base[k], k)]
    write_csv(out/"ks_inputs.csv", checks)
    if not all(c["match"] for c in checks):
        raise ValueError("KS inputs changed. Review ks_inputs.csv before interpreting the cases.")
    feedback = PA * .00047**2 * 1e6 * (2.5 + .15)
    diagnostics = {
        "fields_checked": len(checks), "equation_residuals": {},
        "assuming_periodic_70_ml_per_s": {
            "pulmonary_drop_mmHg": (.002+.01+.05+.25)*70,
            "PV_mean_upper_bound_if_PA_max_25_mmHg": 25-(.002+.01+.05+.25)*70,
            "systemic_drop_mmHg": (.003+.05+.5+.52)*70,
        },
        "KG_left_peak_elastance": {
            "pressure_feedback_N_m": feedback,
            "force_form_frozen_stiffness_N_m": 9000-feedback,
            "normalized_frozen_stiffness_N_m": .0004*9000-feedback,
            "force_form_elastic_drive_N": 2.5*.15-20*2.5,
            "restoring_force_at_minus29p1mm_N": 9000*.0291,
        },
    }
    rows = []
    for kind in SOURCES:
        for label, cfg in variants(base[kind], kind):
            row = run(args.eon.resolve(), out, cfg, kind, label, diagnostics)
            if label == "baseline":
                reference = row
            if "LV_peak_mmHg" in row:
                row["LV_change_mmHg"] = row["LV_peak_mmHg"] - reference["LV_peak_mmHg"]
                row["net_AV_change_ml"] = row["net_AV_ml"] - reference["net_AV_ml"]
            rows.append(row)
    write_csv(out/"ks_sensitivity.csv", rows)
    diagnostics["cases"] = rows
    (out/"ks_diagnostics.json").write_text(json.dumps(diagnostics, indent=2, allow_nan=False)
                                            + "\n", encoding="utf-8")
    print(f"KS: {len(checks)} fields, {len(rows)} cases. See {out}/ks_sensitivity.csv")


if __name__ == "__main__":
    main()
