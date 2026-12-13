"""Audit raw EON waveforms and report two definitions of multi-start error."""
import csv
import json
from pathlib import Path
import numpy as np
from parameters import cohort

ROOT = Path("output")
N = 100
# van Osta et al. 2025 `3d. Values are reported, not simulated here.
PAPER = {"stable": 9939, "V": [1.7e-10, 7.1e-6, 4.5e-3],
         "p": [1.4e-9, 1.2e-6, 2.9e-2]}


def require(value, message):
    if not value:
        raise ValueError(message)


def write(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    output, targets = [], []
    for i, (n, p, q) in enumerate(cohort()):
        base = ROOT / f"target-{i}"
        with base.with_suffix(".csv").open(newline="") as f:
            records = list(csv.DictReader(f))
        require([(int(r["target"]), int(r["source"])) for r in records] ==
                [(i, j) for j in range(-1, N)], "missing or reordered source")
        wave = np.fromfile(base.with_suffix(".f64"), dtype="<f8").reshape(N+1, n, 2)
        require(np.isfinite(wave).all(), "nonfinite trace")
        flags = np.array([r["status"] == "ok" for r in records])
        require(flags[0] and flags[1:].any(), f"missing target reference {i}")
        for r, trace, ok in zip(records, wave, flags):
            if ok:
                require(int(r["beats"]) == 100 and np.min(trace[:, 0]) > 0 and
                        np.ptp(trace[:, 1]) > 1, "invalid completed beat")
                require(0 <= float(r["drift_ml"]) < 1e-5, "invalid volume budget")
            else:
                require(not np.any(trace), "expected empty failed record")
        mean = wave[1:][flags[1:]].mean(axis=0)
        baseline_diff = np.abs(wave[1:] - wave[0]).mean(axis=1)
        mean_diff = np.abs(wave[1:] - mean).mean(axis=1)
        for j, rec in enumerate(records[1:]):
            rec["reference_MAE_V"], rec["reference_MAE_p"] = (
                baseline_diff[j] if flags[j+1] else (None, None))
            rec["mean_MAE_V"], rec["mean_MAE_p"] = (
                mean_diff[j] if flags[j+1] else (None, None))
            rec["PFC_pressure_error"] = float(rec["map_mmHg"]) - p
            rec["PFC_flow_error"] = float(rec["vr_ml_s"]) - q
            output.append(rec)
        targets.append(dict(target=i, period_ms=n, p0_mmHg=p, q0_ml_s=q,
                            **{k:v for k,v in records[0].items() if k not in ("target","source")}))
    write(ROOT/"comparisons.csv", output)
    write(ROOT/"targets.csv", targets)
    ok = [r for r in output if r["status"] == "ok"]
    require(len(output) == N*N and len(ok) >= N, "empty transfer")
    summary = {"attempted": len(output), "stable": len(ok),
               "max_drift_ml": max(float(r["drift_ml"]) for r in ok),
               "LA_over_50": sum(float(r["max_LA_mmHg"]) > 50 for r in ok)}
    for prefix in ("reference", "mean"):
        for signal in ("V", "p"):
            key = prefix+"_MAE_"+signal
            summary[key] = np.percentile([r[key] for r in ok], [2.5, 50, 97.5]).tolist()
            worst = max(ok, key=lambda r: r[key])
            summary[key+"_max"] = [float(worst[key]), int(worst["target"]), int(worst["source"])]
        summary[prefix+"_within_0.1"] = sum(
            1 for r in ok if max(r[prefix+"_MAE_V"], r[prefix+"_MAE_p"]) <= .1)
    for k in ("PFC_pressure_error", "PFC_flow_error"):
        summary["max_abs_"+k] = max(abs(r[k]) for r in ok)
    # Report small vs large venous return separately. Table 1 caps q0 at
    # 6 L/min, but the authors' implementation extends to 10 L/min.
    for label, subset in (("q0_le_6", [r for r in ok if targets[int(r["target"])]["q0_ml_s"] <= 100]),
                          ("q0_gt_6", [r for r in ok if targets[int(r["target"])]["q0_ml_s"] > 100])):
        if subset:
            summary[label] = dict(count=len(subset), median_V=float(np.median(
                [r["reference_MAE_V"] for r in subset])),
                median_p=float(np.median([r["reference_MAE_p"] for r in subset])))
    stats = dict(EON=summary, published_CircAdapt=PAPER)
    (ROOT/"summary.json").write_text(json.dumps(stats, indent=2, allow_nan=False)+"\n")
    print("RESULT", json.dumps(stats, allow_nan=False))
    # This tests restart reproducibility only, not equivalent heart mechanics.
    require(len(ok)==N*N and summary["LA_over_50"]==0 and
            summary["reference_within_0.1"] == N*N and
            summary["mean_within_0.1"] == N*N, "restart targets missed")


if __name__ == "__main__":
    main()
