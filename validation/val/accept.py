"""VAL-09. Apply versioned numerical and paper criteria without masking failures."""
import argparse
import csv
import json
import math
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        data = list(csv.DictReader(stream))
    if not data:
        raise ValueError(f"Missing data in {path}")
    return data


def evaluate(out):
    config = yaml.safe_load((HERE/"criteria.yaml").read_text())
    limits, paper = config["numerical"], config["literature"]
    verdicts = []

    def check(group, case, name, value, upper, lower=0):
        value = float(value)
        if not math.isfinite(value):
            raise ValueError(f"Nonfinite {case}/{name}")
        ok = lower <= value <= upper
        verdicts.append(dict(group=group, case=case, metric=name, value=value,
                             lower=lower, upper=upper, status="PASS" if ok else "FAIL"))

    def num(case, name, value, upper):
        check("numerical", case, name, value, upper)

    for case, path in [("ks", "ks/ks_inputs.csv"), ("sharma", "sharma_parameters.csv")]:
        inputs = rows(out/path)
        num(case, "input_mismatches", sum(r["match"] != "True" for r in inputs), 0)
    meta = json.loads((out/"ks/ks_diagnostics.json").read_text())
    for kind in ("simple", "full"):
        errors = meta["equation_residuals"][kind]
        for key in ("volume_balance_ml", "chamber_pressure_mmHg", "valve_law_ml_s",
                    "vascular_storage_ml", "vein_pressure_mmHg"):
            num("ks_"+kind, key, errors[key], limits["algebraic_and_balance"])
    metrics = {r["case"]: r for r in rows(out/"literature/metrics.csv")}
    for key, row in metrics.items():
        num(key, "volume_drift_mL", row["drift_mL"], limits["volume_drift_mL"])
    for key in ("ks_simple", "ks_full", "sharma"):
        base = metrics[key]
        change = abs(float(base["AV_net_mL"])-float(metrics[key+"_half_dt"]["AV_net_mL"]))
        num(key, "net_half_step_mL", change, limits["net_half_step_mL"])
        if key.startswith("ks"):
            check("paper", key, "nonperiodic_beat11", int(base["periodic"] != "True"), 0)
            num(key, "nonperiodic_extended", int(metrics[key+"_extended"]["periodic"] != "True"), 0)

    contacts = rows(out/"contacts.csv")
    if len(contacts) != 32:
        raise ValueError("Expected two models, four variants and four valves")
    for key in ("ks_full", "sharma"):
        selected = [r for r in contacts if r["case"].startswith(key)]
        if len(selected) != 16:
            raise ValueError(f"Missing contacts for {key}")
        for field in ("outward", "adverse_flow", "angle_violation_rad", "closed_leak", "flow_law_max"):
            num(key, "worst_"+field, max(float(r[field]) for r in selected), 1e-8)
        missing = sum(int(r[f]) == 0 for f in ("low_hits","high_hits","reverse_samples")
                      for r in selected)
        num(key, "missing_contact_or_reverse", missing, 0)
        for valve in ("MV", "AV", "TV", "PValve"):
            m = {r["variant"]: float(r["net_mL"]) for r in selected if r["valve"] == valve}
            delta = max(abs(m["bounded"+s]-m["end_step"+s]) for s in ("", "_half_dt"))
            num(key, valve+"_stage_change_mL", delta, limits["stage_net_change_mL"])

    stiff = json.loads((out/"stiff.json").read_text())["cases"]
    for key in ("ks_simple", "sharma"):
        d = stiff[key]
        for solver in ("Radau","BDF"):
            delta = abs(d[solver]["net_AV_mL"]-d["eon_net_AV_mL"])
            num(key, solver+"_net_mL", delta, limits["stiff_net_mL"])
        for comparison in ("eon_vs_radau", "eon_vs_bdf", "bdf_vs_radau"):
            signals = d[comparison]
            groups = [("pressure_volume", ("P_", "V_"), 20), ("flow", ("Q_",), 10)]
            if key == "sharma":
                groups.append(("angle", ("Theta_",), 4))
            for name, starts, count in groups:
                values = [v["nrmse_pct"] for k,v in signals.items() if k.startswith(starts)]
                if len(values) != count or not all(x is not None and math.isfinite(x) for x in values):
                    raise ValueError(f"Incomplete {comparison} {key} {name}")
                limit = "reference_pair_pct" if comparison == "bdf_vs_radau" else "stiff_"+name+"_pct"
                num(key, comparison+"_"+name+"_pct", max(values), limits[limit])

    for key in ("ks_simple", "ks_full", "sharma_s1", "sharma_s2", "sharma_s3"):
        group = "exploratory" if key.startswith("sharma") else "paper"
        for name, ref in paper[key].items():
            relative = 100*abs(float(metrics[key][name])/ref-1)
            check(group, key, name+"_error_pct", relative, paper["peak_error_pct"])
    for name, (lo, hi) in paper["sharma_ranges"].items():
        check("paper", "sharma", name, metrics["sharma"][name], hi, lo)
    for metric in paper["sharma_s3"]:
        expected = paper["sharma_s3"][metric] - paper["sharma_s2"][metric]
        delta = float(metrics["sharma_s3"][metric])-float(metrics["sharma_s2"][metric])
        check("exploratory", "sharma_s3", metric+"_wrong_direction", int(expected*delta <= 0), 0)
    curves = rows(out/"curves.csv")
    if len(curves) != 15:
        raise ValueError("Expected 12 phase comparisons and 3 direct PV comparisons")
    for r in curves:
        group = "exploratory" if r["case"].startswith("sharma_s") else "paper"
        check(group, r["case"], r["channel"]+"_nrmse_pct", r["nrmse_pct"], paper["curve_nrmse_pct"])
    return verdicts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--numerical-only", action="store_true", help="only numerical failures affect exit code")
    args = p.parse_args()
    verdicts = evaluate(args.out)
    with (args.out/"acceptance.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, list(verdicts[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(verdicts)
    failed = set()
    for group in ("numerical", "paper", "exploratory"):
        checks = [r for r in verdicts if r["group"] == group]
        count = sum(r["status"] == "FAIL" for r in checks)
        if count:
            failed.add(group)
        print(f"{group}: {len(checks)-count}/{len(checks)} passed, {count} failed")
    if "numerical" in failed:
        return 1
    return 2 if failed and not args.numerical_only else 0


if __name__ == "__main__":
    raise SystemExit(main())
