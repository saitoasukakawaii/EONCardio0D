"""Compare aligned waveform cases with the legacy Studio-patched 0D binary."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def cases():
    for kind, node, key, values in (("pressure", "Pressure", "P", [80, 100, 80]),
                                     ("flow", "Junction", "Qsource", [5, 15, 5])):
        config = dict(hr=60, steps_per_cycle=100, min_cycles=2, max_cycles=5,
                      modules=[{"name": "In", "type": node, key: values[0]},
                               {"type": "R", "name": "res", "from": "In", "to": "Out", "R": 1},
                               dict(type="Pressure", name="Out", P=0)])
        yield kind, config, [dict(name="In", kind=kind, samples=list(zip([0, .5, 1], values)))]
    tank = dict(type="C", name="C1", C=1, Vinit=80)
    config = dict(hr=75, steps_per_cycle=100, max_cycles=60,
                  modules=[tank, {"type": "R", "name": "R1", "from": "C1", "to": "Out", "R": 1},
                           dict(type="Pressure", name="Out", P=0)])
    yield "reference_and_injection", config, [
        dict(name="C1", kind="reference", samples=[[0, 0], [.4, 5], [.8, 0]]),
        dict(name="C1", kind="injection", samples=[[0, 80], [.4, 90], [.8, 80]])]
    yield "balanced_injection", dict(hr=75, steps_per_cycle=100, max_cycles=5, modules=[tank]), [
        dict(name="C1", kind="injection", samples=[[0, 0], [.2, 10], [.4, 0], [.6, -10], [.8, 0]])]


def run(exe, config, waves):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        case, side = root/"case.json", root/"bc.json"
        case.write_text(json.dumps(config), encoding="utf8")
        side.write_text(json.dumps(waves), encoding="utf8")
        output = subprocess.check_output([exe, case, "--out", root/"out", "--studio-boundaries", side],
                                         timeout=15)
        report = json.loads(output)
        if not report["converged"] or not 0 <= report["volume_max_drift_ml"] < 1e-6:
            raise ValueError(f"Convergence or inventory failure in {exe}")
        with (root/"out/case.csv").open(encoding="utf8", newline="") as stream:
            rows = [{k:float(x) for k, x in row.items()} for row in csv.DictReader(stream)]
        if len(rows) != 100 or not all(math.isfinite(x) for row in rows for x in row.values()):
            raise ValueError(f"Invalid waveform from {exe}")
        return rows


def compare(legacy, candidate, name, cfg, waves, method):
    config = dict(cfg, integrator=method)
    old, new = (run(exe, config, waves) for exe in (legacy, candidate))
    if not old[0].keys() <= new[0].keys():
        raise ValueError("Missing a legacy column")
    err = max(abs(a[k]-b[k]) for a, b in zip(old, new) for k in a)
    if err >= 1e-8:
        raise ValueError((name, method, err))
    if name in ("flow", "pressure"):
        lo, hi, _ = (point[1] for point in waves[0]["samples"])
        for row in new:
            expected = lo+(hi-lo)*(1-abs(2*row["phase_s"]-1))
            if max(abs(row[k]-expected) for k in ("Q_res", "P_In")) >= 1e-8:
                raise ValueError("Incorrect triangular drive")
    elif name == "reference_and_injection":
        diff = [r["P_C1"]-r["V_C1"] for r in new]
        if max(diff) <= 4.95 or abs(min(diff)) >= 1e-5 or abs(sum(r["Q_R1"] for r in new)/len(new)-85) >= .2:
            raise ValueError("Incorrect reference pressure or mean outflow")
    else:
        v = [r["V_C1"] for r in new]
        if abs(max(v)-min(v)-2) >= .01:
            raise ValueError("Incorrect net injection")
    return dict(case=name, integrator=method, max_abs_common=err, samples=len(new),
                new_columns=sorted(new[0].keys()-old[0].keys()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path, help="Studio-patched executable built on the original base")
    parser.add_argument("candidate", type=Path, help="0D with native --studio-boundaries support")
    args = parser.parse_args()
    print(json.dumps([compare(args.legacy.resolve(strict=True), args.candidate.resolve(strict=True),
                              name, config, waves, method)
                      for name, config, waves in cases() for method in ("backward_euler", "rk4")],
                     indent=2, allow_nan=False))
