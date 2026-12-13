"""Compare opt-in diagnostics to unchanged default outputs, without long paper runs."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

CASE = {
    "title": "synthetic diagnostic smoke",
    "hr": 60, "steps_per_cycle": 100, "min_cycles": 2, "max_cycles": 2, "tol": 1e-8,
    "modules": [
        {"type": "C", "name": "A", "C": 2, "Vinit": 30},
        {"type": "C", "name": "B", "C": 3, "Vinit": 15},
        {"type": "R", "name": "return", "from": "B", "to": "A", "R": 4},
        {"type": "Valve", "name": "valve", "from": "A", "to": "B", "R": 2},
    ],
}


def run(exe, case, out, flag):
    cmd = [str(exe), str(case), "--out", str(out)]
    if flag:
        cmd.append("--diagnostics")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode not in (0, 2):
        raise RuntimeError(result.stderr + result.stdout)
    return result.returncode, json.loads(result.stdout)


def main(build, out):
    out.mkdir(parents=True, exist_ok=True)
    options = [build/"Release"/"eon-cardio0d.exe", build/"eon-cardio0d",
               build/"eon-cardio0d.exe"]
    exe = next((p.resolve() for p in options if p.is_file()), None)
    if exe is None:
        raise FileNotFoundError(options)
    for method in ("backward_euler", "rk4"):
        inp = dict(CASE, integrator=method)
        case = out/(method+".json")
        case.write_text(json.dumps(inp), encoding="utf-8")
        standard, extra = out/"default", out/"diagnostics"
        rc0, old = run(exe, case, standard, False)
        rc1, new = run(exe, case, extra, True)
        report = new.pop("diagnostics")
        if rc0 != rc1 or old != new or "diagnostics" in old:
            raise AssertionError("Opt-in modified default summary or exit status")
        if (standard/(method+".csv")).read_bytes() != (extra/(method+".csv")).read_bytes():
            raise AssertionError("Opt-in modified waveform")
        with (extra/(method+".csv")).open(newline="") as f:
            rows = list(csv.DictReader(f))
        dt = new["dt_s"]
        for branch in report["branch_transport"]:
            name = branch["branch"]
            col = ("Mean_Q_" if method=="rk4" else "Q_")+name
            signed = dt * sum(float(row[col]) for row in rows)
            if abs(signed-branch["net_ml"])>1e-9 or abs(
                branch["forward_ml"]-branch["reverse_ml"]-branch["net_ml"])>1e-9:
                raise AssertionError("Discrete transport mismatch")
        if len(report["valves"]) != 1:
            raise AssertionError("Missing valve diagnostics")
        if new["volume_max_drift_ml"]>1e-7:
            raise AssertionError("Synthetic closed-loop volume drift")
        print(method, "unchanged default waveform, stage/endpoint signed flow audit passed")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--build",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    main(a.build,a.out)
