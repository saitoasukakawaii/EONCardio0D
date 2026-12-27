"""Offline regression. Numerical error and disagreements with paper are separate."""
import argparse
from decimal import Decimal
from itertools import product
import math
from pathlib import Path
import subprocess

from common import CHANNELS, LIMITS, MODES, NAMES, read, series
from comparison import METHODS, bound_test, curves, objective, points, sensitivity
from numerics import initial
from tables import HERE, columns, header, make_tables, require
from transients import GRIDS, compare


def close(x, y, tol=1e-9):
    require(abs(float(x)-float(y)) <= tol, f"{x} vs {y}")


def check_row(row, expected, tol=1e-9):
    require(row.keys() == expected.keys(), "different fields")
    for key, val in expected.items():
        if val is None or val == "":
            require(row[key] == "", key)
        elif isinstance(val, str):
            require(row[key] == val, key)
        elif isinstance(val, int):
            require(float(row[key]) == val, key)
        else:
            close(row[key], val, tol)


def indexed(name, keys, expected):
    rows = read(name+".csv")
    lut = {tuple(r[k] for k in keys.split()): r for r in rows}
    require(len(rows) == len(lut) and set(lut) == set(expected), name+" coverage")
    return lut


SUBJECTS = ("1", "2", "3", "4")
PARTS = ("minute", "probes")


def verify_tables(xml=None):
    if xml:
        for file, contents in make_tables(xml).items():
            require((HERE / file).read_text(encoding="utf8") == contents, file)
    require((HERE / "profiles.hpp").read_text(encoding="utf8") == header(), "C++ presets")
    stars = read("initial.csv")
    exp = [dict(subject=s, **r) for s, col in enumerate(columns(), 1) for r in initial(col)]
    require(len(stars) == len(exp) == 104, "initial cells")
    for row, expected in zip(stars, exp):
        check_row(row, expected, 1e-13)
    misses = {(r["subject"], r["name"]) for r in stars if r["within"] == "0"}
    require(misses == {(s, "diastole_59") for s in SUBJECTS} | {("2", "ped0"), ("4", "ped0")},
            "initial discrepancy changed")
    for row in read("table4.csv"):
        require(sum(Decimal(row[k]) for k in CHANNELS) == Decimal(row["total"]), "Table 4 sum")

def verify_graphics():
    paths = {k: read(f"paths_{k}.csv") for k in CHANNELS}
    axes = {(int(r["subject"]), r["channel"]): r for r in read("axes.csv")}
    markers = read("markers.csv")
    require(len(axes) == 12 and len(markers) == 439, "panels/markers")
    for k in CHANNELS:
        require([(int(r["subject"]), int(r["minute"])) for r in paths[k]]
                == list(product(range(1, 5), range(501))), "curve coordinates")
        for s in range(1, 5):
            a = axes[s, k]
            require(float(a["tick_error_pt"]) < .15 and
                    int(a["t_max"]) == (600 if k == "hr" and s == 4 else 500), "axis")
            seq = [r for r in markers if int(r["subject"]) == s and r["channel"] == k]
            n = 37 if s in (1, 3) or (k == "hr" and s == 4) else 36
            require(len(seq) == int(a["count"]) == n, "marker count")
            require([int(r["index"]) for r in seq] == list(range(1, n+1)), "marker index")
            times = [float(r["minute"]) for r in seq]
            require(times == sorted(set(times)) and -.3 < times[0] < 0 < times[1] and
                    times[-1] <= 500, "marker time")
            for r in seq:
                require(float(a["y_min"]) <= float(r["observed"]) <= float(a["y_max"]), "marker scale")
            for style in ("solid", "dashed"):
                for r in paths[k]:
                    if int(r["subject"]) != s or not r[style]:
                        continue
                    require(float(r[style+"_low"]) <= float(r[style]) <= float(r[style+"_high"]),
                            "path envelope")
    return paths, axes, markers


def verify_numerics():
    numerical = indexed("numerical", "subject mode steps_per_min",
                        product(SUBJECTS, MODES, ("100", "200", "400")))
    for r in numerical.values():
        require(all(0 <= float(r[k]) < limit for k, limit in LIMITS.items()) and
                float(r["error_ml"]) < 1e-6 and int(r["splits"]) == 0, "fixed grid")
        for k, limit in LIMITS.items():
            v = r["step_"+k]
            require(v == "" if r["steps_per_min"] == "100" else 0 <= float(v) < limit, "halving")
    for row in indexed("reference", "subject mode part", product(SUBJECTS, MODES, PARTS)).values():
        require(all(0 <= float(row[k]) < tol/1000 for k, tol in LIMITS.items()), "tolerance change")
    tr = indexed("transients", "subject mode grid part",
                 product(SUBJECTS, MODES, map(str, GRIDS), PARTS))
    for (s, mode, g, part), row in tr.items():
        startup = (s, g, part) == ("4", "100", "probes")
        require([int(row[k+"_out"]) for k in LIMITS] ==
                ([3, 0, 0, 1] if startup else [0, 0, 0, 0]), "missed early transient")
        require((float(row["peak_ratio"]) > 1) == startup, "peak discrepancy")
        close(row["peak_ratio"], max(float(row[k])/tol for k, tol in LIMITS.items()))
    for row in indexed("steps", "subject mode", product(SUBJECTS, MODES)).values():
        require(float(row["checks"]) == 50000+2*float(row["rejected"]) and
                0 <= float(row["accepted_ratio"]) <= 1 and
                float(row["local_error_ml"]) < 1e-6 and float(row["max_error_ml"]) < 1e-6,
                "local control or balance")
    return tr


def verify_costs():
    methods = ("raw", "solid", "edge", "integer")
    costs = indexed("costs", "subject method cost", product(SUBJECTS, methods, ("J", "J_nobase")))
    for (s, method, label), r in costs.items():
        close(r["paper"], columns()[int(s)-1][label])
        close(r["value"], sum(float(r[k]) for k in CHANNELS))
        require(float(r["low"]) <= float(r["paper"]) <= float(r["high"]) and
                float(r["low"]) <= float(r["value"]) <= float(r["high"]) and
                abs(float(r["value"])-float(r["paper"])) > .00005 and
                r["printed"] == "0" and r["feasible"] == "1", "cost interpretation")
    parameters = [r["parameter"] for r in read("table4.csv")]
    require(len(set(parameters)) == 16, "16 free parameters")
    raw = indexed("response", "subject parameter method",
                  product(SUBJECTS, parameters, ("raw", "integer")))
    detail = []
    for (s, k, method), row in raw.items():
        record = {**row, **{j: float(row[j]) for j in CHANNELS},
                  "reversed_ends": int(row["reversed_ends"])}
        require(float(row["error_ml"]) < 1e-6, "perturbation balance")
        require(bool(record["reversed_ends"]) == (s == "2" and k == "vv_min"), "venous endpoints")
        if float(columns()[int(s)-1][k]) == 0:
            require(all(record[j] == 0 for j in CHANNELS), "zero perturbation")
        detail.append(record)
    calc = list(sensitivity(detail))
    rows = read("sensitivity.csv")
    require(len(rows) == len(calc) == 160, "sensitivity rows")
    for r, expected in zip(rows, calc):
        check_row(r, expected)
        require(not int(r["printed"]), "sensitivity sum discrepancy")
    require(rows[0]["parameter"] == "vv_min" and rows[1]["parameter"] == "hr_max",
            "signed sensitivity ranking")
    return costs

def verify_run(exe, full, tr, costs, paths, axes, markers):
    states = indexed("states", "subject mode",
                     product(SUBJECTS, (*MODES, "equilibrium", "rounded", "log10")))
    lines = indexed("curves", "subject channel mode phase",
                    product(SUBJECTS, CHANNELS, METHODS, ("all", "before", "during", "after")))
    envelopes = indexed("bounds", "subject", ((s,) for s in SUBJECTS))
    for s, col in enumerate(columns(), 1):
        p = {k: float(v) for k, v in col.items()}
        data = {mode: series(exe, s, mode) for mode in (*MODES, "equilibrium", "rounded", "log10")}
        for mode, a in data.items():
            for k in NAMES:
                close(a[k][-1], states[str(s), mode][k], 2e-7)
            if mode in METHODS:
                for k in CHANNELS:
                    for expected in curves(s, p, k, mode, a, paths[k]):
                        check_row(lines[str(s), k, mode, expected["phase"]], expected, 3e-7)
        if s == 2:
            require(data["nominal"] == data["no_refill"], "zero refill changed the trajectory")
        for k, tol in LIMITS.items():
            close(data["baseline"][k][-1], data["equilibrium"][k][0], tol)
        bound = bound_test(s, p, data["nominal"], paths["hr"])
        check_row(envelopes[str(s),], bound)
        require((bound["outside_pt"], bound["outside_pt_and_round"]) ==
                ((397, 395) if s == 4 else (0, 0)), "Figure 3 envelope")
        saved = read(f"pressure_{s}.csv")
        require(len(saved) == 3*(501+253), "reference length")
        for mode, part in product(MODES, PARTS):
            group = [r for r in saved if r["mode"] == mode and r["part"] == part]
            ref = {k: [float(r[k]) for r in group] for k in ["minute", *LIMITS]}
            require(len(group) == (501 if part == "minute" else 253) and
                    all(math.isfinite(v) for seq in ref.values() for v in seq), "reference samples")
            for n in GRIDS:
                if not full and not (n == 100 and part == "minute" or
                                     mode == "nominal" and n in (100, "controlled")):
                    continue
                a = data[mode] if part == "minute" and n == 100 else series(exe, s, mode, n, part)
                expected = tr[str(s), mode, str(n), part]
                q = compare(a, ref)
                for k in LIMITS:
                    close(q[k], expected[k], 2e-7)
                    close(q[k+"_out"], expected[k+"_out"])
                if n == "controlled":
                    require(a["accepted_ratio"][-1] <= 1 and a["local_error_ml"][-1] < 1e-6,
                            "controlled trial")
                    if part == "minute":
                        close(a["checks"][-1], 50000+2*a["rejected"][-1])
        if full:
            obs = list(points(s, p, markers, axes, series(exe, s, spacing="step")))
            for row in objective(s, p, obs):
                check_row(costs[str(s), row["method"], row["cost"]], row, 2e-7)

    for mode, count, hit, n in [("nominal", 11, 5571, 6010), ("no_refill", 6, 3116, 5975),
                                ("rounded", 11, 5571, 6010), ("log10", 1, 1562, 6010)]:
        records = [r for r in lines.values() if r["mode"] == mode and r["phase"] == "all"]
        require([sum(int(r[k]) for r in records) for k in ("consistent", "hit", "n")]
                == [count, hit, n], mode+" agreement")
    for args in [[], ["5", "nominal", "100", "end"], ["1", "plus_unknown", "100", "minute"],
                 ["2", "nominal", "0", "end"], ["1", "nominal", "100", "unknown"]]:
        proc = subprocess.run([exe.resolve(), *args], capture_output=True)
        require(proc.returncode == 2 and not proc.stdout, "invalid arguments")


def audit(exe, full=False, xml=None):
    verify_tables(xml)
    paths, axes, markers = verify_graphics()
    tr = verify_numerics()
    costs = verify_costs()
    verify_run(exe, full, tr, costs, paths, axes, markers)
    print("Curcio 2020: 4 groups, 439 markers, 11/12 solid and 6/12 dashed comparisons."
          " HR4 exceeds the analytic envelope. Startup discrepancy retained and controlled.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe", type=Path, required=True)
    p.add_argument("--xml", type=Path)
    p.add_argument("--full", action="store_true", help="all three time steps and all costs")
    args = p.parse_args()
    audit(args.exe, args.full, args.xml)
