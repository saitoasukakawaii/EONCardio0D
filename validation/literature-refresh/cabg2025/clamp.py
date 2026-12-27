"""Appendix C sensitivity. Replace AO by one prescribed pressure reservoir."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT, LEVELS, T, check, crop, curve, integral, read, save_case, within, write
from loop import CycleLimit, solve
from metrics import close, join, phases
from reconstruct import discrepancy

DRIVES = ("self", "zero", "multi")


def sampled(level, channel):
    data = read(ROOT/f"loop/wave/primary_{level}.csv")
    return [float(r["phase_s"]) for r in data], [float(r[channel]) for r in data]


def model(level, drive):
    cfg = json.loads((ROOT/f"compact/level_{level}.json").read_text(encoding="utf-8"))
    if drive == "self":
        t, p = sampled(level, "P_AO")
    else:
        t, p = close(curve(ROOT/f"figure/pressure_{drive}.csv"))
    check(t[-1] == T and p[-1] == p[0], "pressure seam")
    ao, = (m for m in cfg["modules"] if m["name"] == "AO")
    ao.clear()
    ao.update(name="AO", type="Pressure", P=p[0])
    cfg["boundaries"] = [dict(name="AO", kind="pressure", samples=list(zip(t, p)))]
    cfg["title"] = f"Conditional AO pressure drive {drive}, diameter reduction {level}%"
    return cfg


def gap(source, target):
    end = min(source[0][-1], target[0][-1])
    t, q = crop(*source, 0., end)
    x, y = crop(*target, 0., end)
    mean, target_mean = integral(t, q)/end, integral(x, y)/end
    check(mean > 0. and target_mean > 0., "nonpositive mean")
    rms, error = discrepancy(t, q, (x, y))
    shape = discrepancy(t, [v/mean for v in q], (x, [v/target_mean for v in y]))[1]
    return dict(support_s=end, mean_ml_s=mean, target_ml_s=target_mean, mean_gap_ml_s=mean-target_mean,
                mean_error=mean/target_mean-1, rms_ml_s=rms, absolute_nrms=error, shape_nrms=shape,
                mean_match=int(abs(mean/target_mean-1)<=.10), amplitude_match=int(error<=.10),
                shape_match=int(shape<=.10))


def upper(trace, folder):
    data, reference = {}, []
    pressure = curve(ROOT/"figure/pressure_multi.csv")
    for r in read(ROOT/"upper/q_axes.csv"):
        level = int(r["reduction"])
        split = float(r["split_s"])
        flow = curve(ROOT/f"upper/upper_{level}.csv")
        data[level] = flow, split
        result, err = phases(trace, *join(pressure, flow), split)
        comparison = gap(curve(ROOT/f"figure/distal_{level}.csv"), flow)
        reference.append(dict(reduction=level, split_s=split, absolute_ds=result["diastolic_systolic_ratio"],
                              trace_error=err, **comparison))
    write(folder/"upper_vs_distal.csv", reference)
    return data


def run(exe, trace, folder, temp):
    folder.mkdir(parents=True, exist_ok=True)
    measures = upper(trace, folder)
    rows = []
    for level in LEVELS:
        target, split = measures[level]
        native = sampled(level, "Q_Zpa")
        for drive in DRIVES:
            cfg = model(level, drive)
            first = {}
            try:
                out, flow, wave = solve(exe, temp, cfg)
            except CycleLimit as exc:
                first = exc.report
                cfg["max_cycles"] = 960
                out, flow, wave = solve(exe, temp, cfg)
            if level == 75 and drive == "multi":
                save_case(folder, "multi_75", cfg)
            t, q, p = (wave[k] for k in ("phase_s", "Q_Zpa", "P_AO"))
            axis, pressure = zip(*cfg["boundaries"][0]["samples"])
            pdiff = max(abs(v-within(axis, pressure, u)) for u, v in zip(t, p))
            check(pdiff < 1.e-8, "pressure interpolation")
            result, err = phases(trace, t, p, q, split)
            e = out["energy"]
            check(e["max_stage_error_w"] < 1.e-9 and abs(e["accounted_error_j"]) < 1.e-7,
                  "energy ledger")
            check(abs(flow["Zpa"]-flow["Zpv"]) < 1.e-5, "coronary balance")
            self_gap = discrepancy(t, q, native)[1]
            row = dict(drive=drive, reduction=level, n=cfg["steps_per_cycle"]*cfg["rk4_substeps"],
                       steps=e["substeps"], cycles=out["cycles"], beat_error=out["beat_error"],
                       first_limit=first.get("cycles",""), first_error=first.get("beat_error",""),
                       boundary_ml=out["boundary_net_ml"], volume_residual_ml=out["volume_max_drift_ml"],
                       pressure_check_mmhg=pdiff, port_j=e["port_j"], stage_error_w=e["max_stage_error_w"],
                       aortic_ejection_ml_s=flow["AV"], arterial_ml_s=flow["Zpa"], venous_ml_s=flow["Zpv"],
                       endo_epi=flow["Endo.in"]/flow["Epi.in"], native_nrms=self_gap,
                       self_match=int(self_gap<=.01) if drive=="self" else "",
                       ds=result["diastolic_systolic_ratio"], trace_error=err, **gap((t, q), target))
            rows.append(row)
            fields = ("phase_s", "P_AO", "P_SV", "P_LV", "Q_AV", "Q_Zpa")
            write(folder/"wave"/f"{drive}_{level}.csv",
                  ({k: wave[k][i] for k in fields} for i in range(len(t))))
            print(f"{drive:5} {level:2d}% {row['cycles']:3d} beats, Q={flow['Zpa']:.5f}, "
                  f"vs native {self_gap:.3%}, upper {row['absolute_nrms']:.2%}, "
                  f"shape {row['shape_nrms']:.2%}, D/S {row['ds']:.3f}", flush=True)
            write(folder/"summary.csv", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT/"clamp")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        run(args.exe.resolve(), args.trace.resolve(), args.out, Path(tmp))
