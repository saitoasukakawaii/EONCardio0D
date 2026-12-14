"""New synthetic legacy-activation comparison, not a historical paper replay."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess


def fixture(method, activation):
    chamber = dict(type="Chamber", name="H", activation=activation,
                   Vinit=60.0, V0=10.0, Pext=0.1, start=0.92)
    if activation == "cosine_exp":
        chamber.update(Ees=0.2, A=1.0, B=0.01, Tmax=0.10,
                       transition=0.15, tau=0.04)
    else:
        chamber.update(Ep=0.02, Ea=0.18, rise=0.08, fall=0.15)
    return dict(title="synthetic legacy activation compatibility", hr=60,
                integrator=method, steps_per_cycle=1000, min_cycles=2,
                max_cycles=2, tol=1e-10,
                modules=[chamber, dict(type="C", name="V", C=2.0, Vinit=35.0),
                         dict(type="Valve", name="out", **{"from": "H", "to": "V"}, R=4.0),
                         dict(type="R", name="return", **{"from": "V", "to": "H"}, R=8.0)])


def run(exe, case, out):
    out.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([str(exe), str(case), "--out", str(out)],
                          capture_output=True, text=True, timeout=60)
    (out / "stdout.json").write_text(proc.stdout, encoding="utf-8")
    (out / "stderr.txt").write_text(proc.stderr, encoding="utf-8")
    if proc.returncode not in (0, 2):
        raise RuntimeError(f"{case.name}: exit {proc.returncode}: {proc.stderr}")
    summary = json.loads(proc.stdout)
    waveform = out / (case.stem + ".csv")
    with waveform.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        names = next(reader)
        rows = [[float(x) for x in row] for row in reader]
    if (len(rows) < 1000 or len(names) < 3
            or any(len(row) != len(names) or not all(map(math.isfinite, row)) for row in rows)):
        raise ValueError(f"{case.name}: malformed or nonfinite waveform")
    if not math.isfinite(summary["volume_max_drift_ml"]) or summary["volume_max_drift_ml"] > 1e-7:
        raise ValueError(f"{case.name}: inventory drift")
    return proc.returncode, summary, waveform.read_bytes(), len(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--before", type=Path, required=True)
    p.add_argument("--after", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    records = []
    for method, activation in [("backward_euler", "cosine"), ("rk4", "cosine"),
                               ("rk4", "cosine_exp")]:
        tag = f"{method}-{activation}"
        case = args.out / (tag + ".json")
        case.write_text(json.dumps(fixture(method, activation), indent=2), encoding="utf-8")
        old = run(args.before.resolve(), case.resolve(), args.out / tag / "before")
        new = run(args.after.resolve(), case.resolve(), args.out / tag / "after")
        rec = dict(case=tag, rows=old[3], exit_equal=old[0] == new[0],
                   summary_equal=old[1] == new[1], waveform_equal=old[2] == new[2],
                   before_sha256=hashlib.sha256(old[2]).hexdigest(),
                   after_sha256=hashlib.sha256(new[2]).hexdigest())
        records.append(rec)
        (args.out / "receipt.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
        if not (rec["exit_equal"] and rec["summary_equal"] and rec["waveform_equal"]):
            raise AssertionError(f"Legacy activation output changed: {tag}")
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    main()
