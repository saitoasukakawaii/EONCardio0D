"""Audit the saved metrics without running the solver or loading SciPy."""
import argparse
from itertools import product
import json
import math
from pathlib import Path
from statistics import median

METHODS = ("backward_euler", "rk4")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index(rows, fields, expected):
    keyed = {tuple(row[f] for f in fields):row for row in rows}
    require(len(keyed) == len(rows) and set(keyed) == set(expected), f"Missing or repeated {fields}")
    return keyed


def check_range(values, limits):
    require(set(values) == set(limits), "Incomplete metrics")
    for key, limit in limits.items():
        require(type(values[key]) in (int, float) and 0 <= values[key] < limit, (key, values[key], limit))


def rcr(report):
    taus = (.5, 3, 6)
    grid = index(report["grid"], ("method", "tau_over_T", "steps"),
                 product(METHODS, taus, (31, 32, 64, 67, 127, 128)))
    for row in grid.values():
        check_range(row["analytic"], dict.fromkeys(("periodic_volume_at_zero_ml", "periodic_inlet_mean_mmhg",
                    "periodic_inlet_endpoint_mmhg", "asymptotic_to_cyclic_mean_ratio", "volume_initial_ml"), 1e-9))
        check_range(row["errors"], {"phase_s":1e-14, "Q_wk.in":1e-8, "P_outlet":1e-9,
                    "inlet_step_ml":1e-9, "inventory_ml":1e-8, "P_inlet":math.inf,
                    "P_wk":math.inf, "V_wk":math.inf, "Q_wk.out":math.inf})
        require(0 <= row["drift_ml"] < 1e-8 and row["exit"] in (0, 2), "Balance or exit status")
    for method, tau in product(METHODS, taus):
        order, limit = (3.5, 2e-6) if method == "rk4" else (.85, .2)
        for ns in ((32, 64, 128), (31, 67, 127)):
            a, b, c = [grid[method,tau,n]["errors"]["P_inlet"] for n in ns]
            require(c < limit, (method, tau, c))
            for x, y in ((a, b), (b, c)):
                if ns[0] == 31:
                    require(y < x, "Off-grid refinement")
                elif x > 1e-8:
                    require(y <= x/2**order, "On-grid refinement")
    pairs = index(report["decomposition"], ("method", "tau_over_T", "vinit_ml"),
                  ((m, t, v) for m, t in product(METHODS, (*taus, 20)) for v in (5, 5+20*t)))
    for (_, tau, v), row in pairs.items():
        d, gap = row["continuous_mean_change_mmhg"], row["continuous_mean_gap_mmhg"]
        require((d > 0 if v == 5 else d < 0) and abs(gap-d/math.expm1(1/tau)) < 1e-9, "Mean difference")
        require(0 <= row["max_abs_difference_mmhg"] < 1e-9, "Finite-beat solution")
    slow = report["slow"]
    for mode in ("cold", "periodic"):
        row = slow[mode]
        e = abs(row["endpoint_transient_mmhg"]+row["endpoint_numerical_error_mmhg"])
        require(abs(e-row["inlet_endpoint_error_mmhg"]) < 1e-9 and 0 <= row["beat_error"] < .01,
                "Slow-load decomposition")
        require(e > .1 if mode == "cold" else e < 1e-8, "Slow-load residual")
    four = index(report["four_inputs"], ("method","tau_over_T","initialized"),
                 product(METHODS, (.5,3,20), (False,True)))
    for (method, _, initialized), row in four.items():
        require(0 <= row["analytic_max_abs"] < 1e-9 and 0 <= row["drift_ml"] < 1e-8, "Four inputs")
        waveform = row["periodic_wave_error_mmhg"]
        if initialized:
            require(0 <= waveform < (2e-6 if method=="rk4" else .25), "Four-input pressure")
        else:
            require(waveform is None, "Unexpected periodic reference")
    print(f"RCR: {len(grid)} grids, {len(pairs)} signed, {len(four)} four-input and two slow-load runs")


def cuff(report):
    limits = dict(pressure_mmhg=.02, volume_ml=.0002, flow_ml_s=.01, residual_ml=1e-8)
    require(report["limits"] == limits, "Unexpected cuff limits")
    rows = index(report["cases"], ("air_ml", "steps"), product((0, 180), (4096, 8192)))
    for row in rows.values():
        check_range(row["metrics"], limits)
        require(row["passed"] is True, "Cuff status")
    print(f"Cuff: {len(rows)} comparisons with pressure-state integration")


def vessel(report):
    ns = (512, 1024, 2048)
    rows = index(report["results"], ("method", "steps"), product(METHODS, ns))
    require(report["columns"] == ["pressure_mmhg", "volume_ml", "flow_ml_s"], "Vessel units")
    for row in rows.values():
        require(len(row["manual_max"]) == len(row["si_max"]) == 3, "Vessel columns")
        require(all(0 <= x < 1e-8 for x in (*row["manual_max"], row["inventory_ml"])), "Manual RCL")
    for method, col in product(METHODS, range(3)):
        a, b, c = (rows[method,n]["si_max"][col] for n in ns)
        factor = 2**(3.5 if method == "rk4" else .85)
        require(0 <= c < b < a < math.inf and c*factor <= b and b*factor <= a, "SI refinement")
    print(f"Vessel: {len(rows)} paired RCL and SI comparisons")


def engineering(report):
    memory = index(report["wrist_peak_memory"], ("cycles", "version"),
                   product((8, 32), ("baseline", "candidate")))
    for cycles in (8, 32):
        a, b = (memory[cycles, v] for v in ("baseline", "candidate"))
        require(a["sha256"] == b["sha256"] and set(a["sha256"]) == {".csv", ".json"}, "Wrist outputs")
        for row in (a, b):
            require(len(row["rss_bytes"]) == 3 and median(row["rss_bytes"]) == row["median_bytes"] > 0,
                    "Peak memory samples")
    nets = index(report["networks"], ("shape", "nodes"), product(("chain","binary"), (16,32,64,128,256,512)))
    for row in nets.values():
        require(abs(row["baseline"]["exchange_ml"]-row["candidate"]["exchange_ml"]) < 1e-9, "Network exchange")
        for sample in (row["baseline"], row["candidate"]):
            require(0 < sample["min_ms"] <= sample["median_ms"] <= sample["max_ms"] < math.inf, "Timing order")
    check_range({k:report["tree"][k] for k in ("dense_max_absolute", "volume_max_residual_ml")},
                {"dense_max_absolute":1e-8, "volume_max_residual_ml":1e-7})
    studio = index(report["studio_aligned"], ("case", "integrator"),
                   product(("pressure","flow","reference_and_injection","balanced_injection"), METHODS))
    require(all(row["samples"] == 100 and 0 <= row["max_abs_common"] < 1e-8 for row in studio.values()),
            "Studio compatibility")
    print(f"Engineering: {len(memory)} peak memory groups, {len(nets)} paired timings, {len(studio)} Studio cases")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).with_name("evidence"))
    args = parser.parse_args()
    for check in (rcr, cuff, vessel, engineering):
        check(json.loads((args.directory/(check.__name__+".json")).read_text(encoding="utf8")))
