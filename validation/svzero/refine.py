#!/usr/bin/env python3
"""Run the closed loop at three resolutions with both native executables."""
import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

from make_pair import make_pair


def run_pair(eon_exe, sv_exe, directory, steps):
    directory.mkdir(parents=True, exist_ok=True)
    eon, sv = make_pair(steps=steps)
    eon_json = directory / "eon_closed_loop.json"
    sv_json = directory / "sv_closed_loop.json"
    eon_json.write_text(json.dumps(eon, indent=2) + "\n")
    out = directory / "results"
    with (directory / "eon.log").open("w") as log:
        subprocess.run([eon_exe, eon_json, "--out", out], stdout=log, check=True)
    summary = json.loads((out / "eon_closed_loop.json").read_text())
    if not summary["converged"]:
        raise ValueError("EON did not reach the periodicity tolerance")
    # Compare identical beat numbers even if EON converges early.
    sv["simulation_parameters"]["number_of_cardiac_cycles"] = summary["cycles"]
    sv_json.write_text(json.dumps(sv, indent=2) + "\n")
    sv_csv = directory / "sv.csv"
    with (directory / "sv.log").open("w") as log:
        subprocess.run([sv_exe, sv_json, sv_csv], stdout=log, check=True)
    compare = Path(__file__).with_name("compare_sv.py")
    result = subprocess.check_output([sys.executable, compare, out / "eon_closed_loop.csv",
                                     sv_csv, "--trace", directory / "trace.csv"])
    (directory / "comparison.json").write_bytes(result)
    data = json.loads(result)
    waves = data["waveforms"]
    return [steps, data["dt_s"], summary["cycles"], data["eon"]["AV_mL_per_beat"],
            data["sv"]["AV_mL_per_beat"], waves["P_AO"]["rmse"],
            waves["V_LV"]["rmse"], waves["Q_AV"]["rmse"],
            max(w["nrmse_pct"] for w in waves.values())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("eon_exe")
    parser.add_argument("sv_exe")
    parser.add_argument("--out", type=Path, default=Path("runs"))
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["steps", "dt_s", "cycles", "eon_AV_mL", "sv_AV_mL",
                     "P_AO_rmse_mmHg", "V_LV_rmse_mL", "Q_AV_rmse_mL_s", "max_nrmse_pct"])
    for n in (2500, 5000, 10000):
        row = run_pair(args.eon_exe, args.sv_exe, args.out / str(n), n)
        writer.writerow([f"{v:.10g}" for v in row])


if __name__ == "__main__":
    main()
