"""Offline checks against archived Radau samples and analytic transfer functions."""
import argparse
import math
from pathlib import Path
import subprocess

from study import GRIDS, META, MODES, SETS, STATE, harmonics, probe, read, require


def near(x, expected, tol):
    require(math.isfinite(x) and abs(x-float(expected)) <= tol, (x, expected, tol))


def archive():
    errors = read("errors.csv")
    lookup = {(r["case"], r["mode"], r["mesh"], int(r["n"])): r for r in errors}
    require(len(lookup) == len(errors) == 108, "scope")
    for name in SETS:
        for mode in MODES:
            for mesh in ("uniform", "graded"):
                for n in GRIDS:
                    row = lookup[name, mode, mesh, n]
                    require(int(row["worst_index"]) in range(n+1), "index")
                    near(0., row["balance_ml"], 1e-8)
                near(0., row["p_mmhg"], .01)
                near(0., row["extension_um"], 1.)
                for key in STATE[3:]+["transport_ml", "net_ml", "path_gap_ml"]:
                    near(0., row[key], .001)
    stability = read("reference.csv")
    require({(r["case"], r["mode"]) for r in stability} ==
            {(case, mode) for case in SETS for mode in MODES} and len(stability) == 9, "reference")
    for row in stability:
        for key, tol in (("tight_defect_ml", 1e-8), ("shift_mmhg", 1e-6),
                         ("shift_um", 1e-5), ("shift_ml", 1e-7)):
            near(0., row[key], tol)
    return lookup


def replay(exe, lookup):
    rows = read("samples.csv")
    used = 0
    n = GRIDS[-1]
    for name in SETS:
        for mode in MODES:
            refs = {int(r["index"]): r for r in rows if r["case"] == name and r["mode"] == mode}
            require(set(range(0, n+1, n//64)) | {1, 2, 3, 4} <= refs.keys(), "sampling")
            used += len(refs)
            for mesh in ("uniform", "graded"):
                summary = lookup[name, mode, mesh, n]
                data = probe(exe, name, mode, n, mesh == "graded")
                require(int(summary["worst_index"]) in refs, "missing peak error")
                require(data[-1][11] == n+int(summary["extra"]), "startup cost")
                near(data[-1][9], 0., 2e-8)
                for i, row in refs.items():
                    x = data[i]
                    near(x[0], row["t_s"], 1e-12)
                    for j, key in enumerate(STATE[1:], start=1):
                        margin = 1e-7 if j == 2 else 2e-8
                        near(x[j], row[key], float(summary[key])+margin)
                    near(x[4]-x[5], x[6]+x[7], 2e-8)
                peak = max(abs(data[i][1]-float(r["p_mmhg"])) for i, r in refs.items())
                near(peak, summary["p_mmhg"], 2e-8)
    require(len(rows) == used, "duplicate or extra samples")
    return used


def scans(exe):
    scales = read("scales.csv")
    freq = read("frequency.csv")
    small = read("small_signal.csv")
    require((len(scales), len(freq), len(small)) == (3, 90, 54), "archive size")
    require([r["case"] for r in scales] == list(SETS), "parameter coverage")
    for saved in scales:
        name = saved["case"]
        meta = probe(exe, name, "parameters")[0]
        for key, x in zip(META, meta):
            near(x, saved[key], 2e-12*max(abs(x), 1e-9))
        near(meta[3]*meta[4], .01, 1e-14)
        for n in GRIDS:
            exact = [r for r in freq if r["case"] == name and int(r["n"]) == n]
            scaled = [r for r in small if r["case"] == name and int(r["n"]) == n]
            require(len(exact) == 5 and len(scaled) == 3, "scan")
            for r in exact:
                near(0., r["discrete_rel"], 1e-7)
                if n >= 1024:
                    near(0., r["continuous_rel"], .005)
            for a, b in zip(scaled, scaled[1:]):
                ratio = float(b["max_normalized"])/float(a["max_normalized"])
                require(.45 < ratio < .56, "amplitude test")
            if n not in (512, 1024, 8192):
                continue
            linear, nonlinear = harmonics(exe, name, meta, n)
            for row, target in zip(linear, exact):
                require(row["signal"] == target["signal"], "frequency channels")
                near(row["continuous_rel"], target["continuous_rel"], 1e-7)
                near(row["discrete_rel"], 0., 1e-7)
                near(row["balance_ml"], 0., 1e-8)
            for row, target in zip(nonlinear, scaled):
                near(row["amplitude_factor"], target["amplitude_factor"], 0.)
                near(row["max_normalized"], target["max_normalized"], 1e-7)
                near(row["rms_normalized"], target["rms_normalized"], 1e-7)
                near(row["balance_ml"], 0., 1e-8)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--exe", type=Path, required=True)
    exe = p.parse_args().exe.resolve()
    for args in ([], ["block", "linear", "256", "graded"], ["s2v", "flow", "256x"],
                 ["s2a", "invalid", "512"], ["unknown", "start", "256"]):
        r = subprocess.run([exe, *args], capture_output=True)
        require(r.returncode == 2 and not r.stdout and r.stderr, "invalid input")
    count = replay(exe, archive())
    scans(exe)
    print(f"Rosalia component: {count} Radau samples x 2 meshes, 3 RC equivalents")


if __name__ == "__main__":
    main()
