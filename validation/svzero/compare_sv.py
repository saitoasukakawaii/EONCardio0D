#!/usr/bin/env python3
"""Compare the common closed-loop case. Inputs are EON and native sv CSVs."""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from make_pair import CHAMBERS, VALVES, VESSELS

# Chamber P is read at the chamber outlet. Vessel P is the inlet pressure.
PRESSURE = dict(LA="LA:MV", LV="LV:AV", RA="RA:TV", RV="RV:PValve",
                AO="AV:AO", SA="J0:SA", SV="J1:SV",
                PA="PValve:PA", PAT="J3:PAT", PV="J4:PV")
VOLUME0 = sum(v[-1] for v in CHAMBERS) + sum(c*p for _, _, c, _, _, p in VESSELS)


def load_eon(path):
    wave = defaultdict(list)
    with path.open(newline="") as src:
        for row in csv.DictReader(src):
            for key, value in row.items():
                wave[key].append(float(value))
    t = wave.pop("phase_s")
    if len(t) < 2 or not all(abs(x - i/len(t)) < 1e-10 for i, x in enumerate(t, 1)):
        raise ValueError("Expected a final one-second EON beat at dt,...,1")
    return t, dict(wave)


def load_sv(path, t):
    # Native output has N+1 phase points. Validate every time and drop t=0.
    data = defaultdict(list)
    times = [0., *t]
    with path.open(newline="") as src:
        for row in csv.DictReader(src):
            values = data[row["name"]]
            if len(values) >= len(times) or not math.isclose(
                    float(row["time"]), times[len(values)], rel_tol=0, abs_tol=1e-10):
                raise ValueError("sv and EON grids differ at " + row["name"])
            values.append(float(row["y"]))
    if any(len(y) != len(times) for y in data.values()):
        raise ValueError("Incomplete sv output")
    data = dict(data)
    sv = {"P_" + k: data["pressure:" + key] for k, key in PRESSURE.items()}
    for name, *_ in CHAMBERS:
        sv["V_" + name] = data["Vc:" + name]
    for name, src, _ in VALVES:
        sv["Q_" + name] = data[f"flow:{src}:{name}"]
    for i, (name, _, c, *_) in enumerate(VESSELS):
        sv["Q_" + name] = data[f"flow:{name}:J{i}"]
        sv["V_" + name] = [c * p for p in sv["P_" + name]]
    closure = {kind: max(abs(y[-1] - y[0]) for key, y in sv.items()
                         if key.startswith(kind + "_")) for kind in ("P", "Q", "V")}
    return {key: y[1:] for key, y in sv.items()}, closure


def mean(y):
    return math.fsum(y) / len(y)


def summary(wave):
    volume = [y for key, y in wave.items() if key.startswith("V_")]
    lv = wave["V_LV"]
    sv = mean(wave["Q_AV"])  # T = 1 s
    return dict(AO_mean_mmHg=mean(wave["P_AO"]), AO_min_mmHg=min(wave["P_AO"]),
                AO_max_mmHg=max(wave["P_AO"]), PA_mean_mmHg=mean(wave["P_PA"]),
                LV_max_mmHg=max(wave["P_LV"]), LV_max_mL=max(lv), LV_min_mL=min(lv),
                LVEF_pct=100 * (max(lv)-min(lv)) / max(lv), AV_mL_per_beat=sv,
                pulmonic_mL_per_beat=mean(wave["Q_PValve"]), CO_L_min=.06*sv,
                final_beat_max_volume_drift_mL=max(abs(math.fsum(v)-VOLUME0)
                                                   for v in zip(*volume)))


def error(x, ref):
    diff = [a-b for a, b in zip(x, ref)]
    rmse = math.sqrt(mean([d*d for d in diff]))
    return dict(rmse=rmse, max_abs=max(map(abs, diff)),
                nrmse_pct=100 * rmse / (max(ref)-min(ref)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("eon_csv", type=Path)
    parser.add_argument("sv_csv", type=Path)
    parser.add_argument("--trace", type=Path, help="optional aligned waveform sample")
    args = parser.parse_args()
    t, eon = load_eon(args.eon_csv)
    sv, closure = load_sv(args.sv_csv, t)
    if set(eon) != set(sv):
        raise ValueError("Mismatched columns: " + str(set(eon) ^ set(sv)))
    if not all(math.isfinite(v) for y in [*eon.values(), *sv.values()] for v in y):
        raise ValueError("Non-finite waveform value")
    errors = {k: error(eon[k], sv[k]) for k in eon}
    result = dict(samples=len(t), dt_s=t[0], initial_volume_mL=VOLUME0,
                  eon=summary(eon), sv=summary(sv), sv_end_minus_start_max_abs=closure,
                  waveforms=errors)
    print(json.dumps(result, indent=2, allow_nan=False))
    if args.trace:
        keys = ("P_AO", "P_PA", "P_LV", "V_LV", "Q_AV", "Q_MV")
        with args.trace.open("w", newline="") as dst:
            writer = csv.writer(dst, lineterminator="\n")
            writer.writerow(["phase_s"] + [k+"_"+s for k in keys for s in ("eon","sv")])
            # Include the end of each of 200 bins (all samples on coarser grids).
            count = min(200, len(t))
            for j in range(1, count + 1):
                i = j * len(t) // count
                writer.writerow([f"{t[i-1]:.10g}"] +
                                [f"{x[k][i-1]:.10g}" for k in keys for x in (eon, sv)])


if __name__ == "__main__":
    main()
