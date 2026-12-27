"""Offline regression of observed discrepancies as well as successful comparisons."""
import argparse
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import avanzolini
import clamp
import compact
import metrics
from reconstruct import residuals
from common import BASE, LEVELS, ROOT, check, read, run


DIGEST = {
    "base": "c5c88caa88fdae238e2e2b538025dadd11865d984da4725836a9fd0a6801f115",
    "figure": "2338a18d5bc2b1281f2e81dbea80027ca2bf0612a7519e33488c529cc1c5b7a9",
    "metrics": "f0d5e5b6a7d149dbd1b4cee3aabcf3865515f956a3eb954a81bf0df940ebf1eb",
    "loop": "f346abfe8b38589acc569730de972c1c0363d867734d5bda80da986f54abc87f",
    "sensitivity": "c498283b5e1e003e8f8069b5d4624ae853b0d3d9f2c28d15468f3031f6f77c0d",
    "compact": "17771a07016919dd805c458e0a196882bf4902a8cdd8314b234615023b32dd73",
    "upper": "379df08442409f3c969953e7383b399da6a5c29ccf2092e3e7ae1bd3251408c4",
    "clamp": "6097dab7a1e68310132e587206987bfffb1f91c3c0d3e3c365a7df967bed13d4",
}


def digest(folder):
    sha = hashlib.sha256()
    for key in sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                      if p.suffix in (".csv", ".json")):
        sha.update(key.encode()+b"\0")
        sha.update((folder/key).read_bytes().replace(b"\r\n", b"\n")+b"\0")
    return sha.hexdigest()


def equivalent(expected, observed, tol=1.e-10):
    check(len(expected) == len(observed), "missing rows")
    for a, b in zip(expected, observed):
        check(a.keys() == b.keys(), "schema mismatch")
        for k in a:
            if a[k] != str(b[k]):
                check(math.isclose(float(a[k]), float(b[k]), rel_tol=tol, abs_tol=tol),
                      (k, a[k], b[k]))


def original(exe, temp):
    table = read(ROOT/"base/table3.csv")
    report, rows = run(exe, BASE, temp, "--energy")
    check(len(rows) == 800 and report["volume_max_residual_ml"] < 1.e-8, "two beats")
    equivalent(table, list(avanzolini.compare(rows[-1])), 1.e-8)
    check([a["field"] for a in table if a["engineering"] == "0"] == ["DX2"] and
          sum(int(a["printed"]) for a in table) == 9, "Table III grading")
    dx, = (r for r in read(ROOT/"base/rounding.csv") if r["field"] == "DX2")
    check(float(dx["table_III"]) < float(dx["corner_min"]) and dx["in_corner_span"] == "0",
          "DX2 outside sampled corner range")
    initial, low, high, x9, x11, lower = avanzolini.precision_bounds()
    check(low < initial < lower < high and initial == Decimal("967.82964")
          and lower-initial > Decimal(".006") and x9 > 13 and x11 > 11,
          "Table III conditional volume bound")
    last = read(ROOT/"base/peripheral_step.csv")[-1]
    check([abs(float(last[k])-v) <= 3. for k, v in
           (("p_mean_pct", 36.), ("pulse_pct", -25.), ("rv_ml_pct", -25.))] ==
          [True, False, False], "peripheral step")


def figures(trace, temp):
    axes = read(ROOT/"figure/q_axes.csv")
    check(len(axes) == 12 and sum(int(r["red"])+int(r["blue"]) for r in axes) == 8056
          and all(r["matched"] == "1" for r in axes), "curve extraction")
    metrics.measurement(trace, ROOT/"figure", temp)
    for f in ("observed.csv", "fig10.csv", "sensitivity.csv"):
        equivalent(read(ROOT/"metrics"/f), read(temp/f))
    labels = read(temp/"fig10.csv")
    direct = [r for r in labels if r["metric"] != "diastolic_resistance_index"]
    check(len(labels) == 32 and all(r["engineering"] == "1" for r in labels) and
          len(direct) == 24 and sum(int(r["printed"]) for r in direct) == 22, "Fig. 10 grading")
    metrics.random_check(trace, 5)


def residual_check(source, data):
    # Native 2t-1, reference 3-2t over [0,1]. MSE=16/3.
    r = residuals([0., .25, 2.], [-1., -.5, 3.], ([0., .75, 1.], [3., 1.5, 1.]), .5)
    for field, value in dict(systole_ml=-1.5, diastole_ml=-.5, rms_ml_s=math.sqrt(16/3),
                             bias_fraction=.75, systole_fraction=.875, sd_fraction=0.,
                             shape_fraction=.25, peak_time_s=0., peak_gap_ml_s=-4.).items():
        check(abs(r[field]-value) < 1.e-12, field)
    r = residuals([0., 1.], [-1., 1.], ([0., 1.], [-2., 2.]), .15)
    check(abs(r["sd_fraction"]-1) < 1.e-12, "pure SD change")
    paired = [r for r in data if r["scenario"] in ("primary", "fixed")]
    errors = read(source/"residuals.csv")
    check(len(errors) == len(paired) == 7, "residual data")
    for details, row in zip(errors, paired):
        check(all(row[key] == details[key] for key in ("scenario", "reduction")), "residual order")
        f = {k: float(v) for k, v in details.items() if k != "scenario"}
        check(abs(f["rms_ml_s"]-float(row["q_rms"])) < 1.e-10 and
              abs(f["bias_fraction"]+f["sd_fraction"]+f["shape_fraction"]-1) < 1.e-10 and
              abs(f["bias_ml_s"]*f["support_s"]-f["systole_ml"]-f["diastole_ml"]) < 1.e-10,
              "residual identity")


def archive():
    source = ROOT/"loop"
    data = read(source/"summary.csv")
    residual_check(source, data)
    main = [r for r in data if r["scenario"] == "primary"]
    check([int(r["reduction"]) for r in main] == list(LEVELS) and
          all(r["mean_match"] == "1" and float(r["stage_error_w"]) < 1.e-9 for r in main)
          and [r["shape_match"] for r in main] == list("1110"), "Fig. 13 comparison")
    check(main[0]["p_match"] == "1" and all(r["p_match"] == "" for r in main[1:]),
          "scope of the single pressure curve")
    limited, = read(source/"short.csv")
    check(limited["exit_code"] == "2" and float(limited["beat_error"]) > 1.e-7
          and main[-1]["cycles"] == "153", "cycle cap")
    ref = read(source/"reference.csv")
    check(len(ref) == 408 and all(r["passed"] == "1" and float(r["maximum"]) <= float(r["limit"])
                                 for r in ref), "independent first beat")
    event = read(source/"event.csv")
    check(len(event) == 2 and abs(float(event[0]["time_s"])-float(event[1]["time_s"])) < 1.e-8
          and all(r["field"] == "V_Endo.v" and float(r["slope_ml_s"]) < 0 for r in event),
          "fixed resistance")
    for r in read(source/"bracket.csv"):
        check(float(r["before_s"]) < float(event[0]["time_s"]) < float(r["rejected_end_s"]),
              "fixed resistance event bracket")
    alt = read(ROOT/"sensitivity/summary.csv")
    err = {r["scenario"]: float(r["mean_error"]) for r in alt if r["reduction"] == "90"}
    check(len(alt) == 32 and len(err) == 8 and err["shorter"] > .29 and err["longer"] < -.29
          and err["ratio"] > .19, "length sensitivity and extrapolation")
    check(len(read(ROOT/"sensitivity/limits.csv")) == 2, "retain failed first attempts")


def pressure_drives(trace, exe, full, temp):
    axes = read(ROOT/"upper/q_axes.csv")
    check(len(axes) == 4 and sum(int(r["red"])+int(r["blue"]) for r in axes) == 2969
          and all(r["matched"] == "1" for r in axes), "upper extraction")
    clamp.upper(trace, temp)
    folder = ROOT/"clamp"
    equivalent(read(folder/"upper_vs_distal.csv"), read(temp/"upper_vs_distal.csv"))
    rows = read(folder/"summary.csv")
    check(len(rows) == 12 and all(float(r["volume_residual_ml"]) < 1.e-7 for r in rows),
          "pressure reservoir balance")
    check([r["self_match"] for r in rows if r["drive"] == "self"] == ["1"]*4,
          "native pressure control")
    check([r["shape_match"] for r in rows if r["drive"] == "multi"] == ["0"]*4,
          "no cross-site promotion")
    cfg = json.loads((folder/"multi_75.json").read_text(encoding="utf-8"))
    check(cfg == json.loads(json.dumps(clamp.model(75, "multi"))), "clamp case drift")
    if full:
        out, values, wave = clamp.solve(exe, temp, cfg)
        row, = (r for r in rows if r["drive"] == "multi" and int(r["reduction"]) == 75)
        check(abs(values["Zpa"]-float(row["arterial_ml_s"])) < 1.e-7 and
              abs(out["boundary_net_ml"]-float(row["boundary_ml"])) < 1.e-5,
              "clamp inlet and exchange")
        for i, sample in enumerate(read(folder/"wave/multi_75.csv")):
            check(max(abs(wave[k][i]-float(x)) for k, x in sample.items()) < 1.e-5,
                  "clamp channel drift")


def replay(exe, full, temp):
    source = ROOT/"loop"
    for level in LEVELS:
        cfg = compact.compact(source, level)
        check(cfg == json.loads((ROOT/f"compact/level_{level}.json").read_text(encoding="utf-8")),
              f"configuration drift at {level}%")
        if full or level == 50:
            compact.compare(exe, source, level, temp, cfg)
    if full:
        result = subprocess.run([exe, source/"cases/fixed_90.json", "--out", temp],
                                text=True, capture_output=True, timeout=240)
        check(result.returncode == 1 and "Nonpositive effective volume in Endo" in result.stderr,
              "expected fixed-resistance termination")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    for key, expected in DIGEST.items():
        check(digest(ROOT/key) == expected, key+" archive changed")
    with TemporaryDirectory() as name:
        temp = Path(name)
        original(args.exe.resolve(), temp)
        figures(args.trace.resolve(), temp)
        archive()
        pressure_drives(args.trace.resolve(), args.exe.resolve(), args.full, temp)
        replay(args.exe.resolve(), args.full, temp)
    print("CABG offline checks passed. Retained DX2, R3, 90% shape and fixed-R discrepancies.")


if __name__ == "__main__":
    main()
