"""Separate internal RK4 steps from the 1 ms output grid, with ledger checks."""
import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from common import LEVELS, ROOT, check, read, save_case, write
from loop import solve


def compact(source, level):
    cfg = json.loads((source/"cases"/f"level_{level}.json").read_text(encoding="utf-8"))
    steps, rem = divmod(cfg["steps_per_cycle"], 890)
    check(steps > 1 and not rem, "invalid fine grid")
    return dict(cfg, steps_per_cycle=890, rk4_substeps=steps)


def compare(exe, source, level, temp, cfg):
    rows = read(source/"wave"/f"primary_{level}.csv")
    ref, = (r for r in read(source/"summary.csv")
            if r["scenario"] == "primary" and int(r["reduction"]) == level)
    n = int(ref["n"])
    s = cfg["rk4_substeps"]
    out, flow, wave = solve(exe, temp, cfg)
    energy = out["energy"]
    check(n == 890*s == energy["substeps"] and energy["evaluations"] == 4*n
          and out["rk4_substeps"] == s and abs(out["dt_s"]-.001) < 1.e-15, "wrong grid")
    check(out["cycles"] == int(ref["cycles"]) and out["beat_error"] <= cfg["tol"],
          "convergence on the reporting grid")
    check(len(rows) == len(wave["phase_s"]) == 891, "lost samples")
    peak = {}
    for k in rows[0]:
        delta = [abs(float(r[k])-v) for r, v in zip(rows, wave[k])]
        check(all(math.isfinite(x) for x in delta), f"invalid {k}")
        peak[k] = max(delta)
    check(peak.pop("phase_s") < 1.e-12 and max(peak.values()) < 1.e-5, str(peak))
    gap = max(abs(flow[key]-float(ref[col])) for key, col in (
        ("AV", "co_ml_s"), ("Zpa", "arterial_ml_s"), ("Zpv", "venous_ml_s"),
        ("Endo.in", "endo_ml_s"), ("Middle.in", "middle_ml_s"), ("Epi.in", "epi_ml_s")))
    tissue = abs(energy["external_j"]-float(ref["tissue_work_j"]))
    loss = abs(next(b["hydraulic_loss_j"] for b in energy["branches"]
                    if b["branch"] == "Zpa")-float(ref["graft_loss_j"]))
    check(gap < 1.e-7 and max(tissue, loss) < 1.e-9 and energy["max_stage_error_w"] < 1.e-9
          and abs(energy["accounted_error_j"]) < 1.e-7, "transport or energy")
    return dict(reduction=level, internal_steps=n, rows=890, substeps=s, cycles=out["cycles"],
                beat_error=out["beat_error"], drift_ml=out["volume_max_drift_ml"],
                max_pressure_gap_mmhg=max(v for k, v in peak.items() if k.startswith("P_")),
                max_flow_gap_ml_s=max(v for k, v in peak.items() if k.startswith("Q_")),
                max_transport_gap_ml_s=gap, tissue_gap_j=tissue, stenosis_branch_gap_j=loss,
                max_stage_error_w=energy["max_stage_error_w"], arterial_ml_s=flow["Zpa"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=ROOT/"loop")
    parser.add_argument("--out", type=Path, default=ROOT/"compact")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    checks = []
    with TemporaryDirectory() as name:
        for level in LEVELS:
            cfg = compact(args.source, level)
            row = compare(args.exe.resolve(), args.source, level, Path(name), cfg)
            save_case(args.out, f"level_{level}", cfg)
            print(row, flush=True)
            checks.append(row)
    write(args.out/"check.csv", checks)


if __name__ == "__main__":
    main()
