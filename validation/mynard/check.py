"""Independent pressure-law checks for the pure 0D Mynard heart.

The two sealed configurations are analytical throughout. The flowing fixture
tests instantaneous constitutive laws on the CLI's reported states, not the
accuracy of the full time integrator. Its cross-links are diagnostic only.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import yaml

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "mynard.yaml"
NAMES = ("LA", "RA", "LV", "RV")
STEPS = 800
PRESSURE_LIMIT = 1.e-7  # mmHg, maximum absolute error over every sample


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def hill(chamber, period):
    # Independently maximize the product over one beat. The relaxation
    # factor is the descending Hill branch, Mueller et al. 2023, eqs 13-16.
    def product(dt):
        rise = (dt / chamber["tau1"]) ** chamber["m1"]
        fall = (dt / chamber["tau2"]) ** chamber["m2"]
        return rise / ((1. + rise) * (1. + fall))

    left, right = 0., period
    for _ in range(95):
        a, b = (2*left + right)/3, (left + 2*right)/3
        if product(a) < product(b):
            left = a
        else:
            right = b
    norm = product((left + right)/2)

    def at(t):
        elapsed = (t - chamber["start"]) % period
        if min(elapsed, period - elapsed) < 1.e-12:
            elapsed = 0.
        return chamber["Ep"] + chamber["Ea"] * product(elapsed) / norm
    return at


def expected_pressure(heart, chambers, wall, volume, outward):
    # T5-T8. Reconstruct the two simultaneous pressure equations per
    # septum without reading the opposite pressure from the output file.
    cavity = math.fsum(volume.values()) + heart["Vextra"]
    pericardial = heart["Kpc"] * math.exp((cavity - heart["Vpc0"]) / heart["Phi"])
    pressure = {}
    for pair in (("LV", "RV"), ("LA", "RA")):
        septum = sum(chambers[n]["kappa"] * wall[n] for n in pair)
        rhs, cross = {}, {}
        for n in pair:
            c = chambers[n]
            e = 1. / (1./wall[n] + 1./septum)
            if n.endswith("A"):
                # Input muAV uses g cm^-7 s^-1. 1 mmHg = 1333.22 dyn/cm^2.
                e -= c["muAV"] * outward[n[0] + "V"] / 1333.22
            pressure_source = e * (volume[n] - c.get("V0", 0.))
            rhs[n] = pericardial + pressure_source * (1. - c["Ks"]*outward[n])
            cross[n] = e / septum
        l, r = pair
        determinant = 1. - cross[l] * cross[r]
        for i, j in ((l, r), (r, l)):
            pressure[i] = (rhs[i] + cross[i]*rhs[j]) / determinant
    return pressure


def check(exe, source, label, folder):
    chambers = {m["name"]: dict(m) for m in source["modules"] if m["type"] == "Chamber"}
    heart, = [m for m in source["modules"] if m["type"] == "MynardHeart"]
    require(set(chambers) == set(NAMES), "Expected four named chambers")
    require(all(heart[n.lower()] == n for n in NAMES), "Unexpected heart mapping")
    # The 2016 erratum, doi:10.1007/s10439-016-1564-z, corrects the 2015 table.
    require((chambers["LA"]["muAV"], chambers["RA"]["muAV"]) == (.033, .05),
            "Check corrected LA/RA piston coefficients")
    if label == "preload":
        chambers["RV"]["Vinit"] += 21.
        chambers["RA"]["kappa"] *= 1.25
        chambers["LV"]["kappa"] *= .75
    modules = [heart, *(chambers[n] for n in ("RA", "LV", "RV", "LA"))]
    flowing = label == "flow"
    if flowing:
        modules.extend([
            {"type": "RL", "name": "Vlink", "from": "LV", "to": "RV", "R": 3., "L": .12},
            {"type": "RL", "name": "Alink", "from": "LA", "to": "RA", "R": .5, "L": .06}
        ])
    period = 60/source["hr"]
    cfg = dict(hr=source["hr"], integrator="rk4", min_cycles=2, max_cycles=2,
               steps_per_cycle=STEPS, tol=1.e-8, modules=modules)
    path = folder / (label + ".yaml")
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    result = subprocess.run([str(exe), str(path), "--out", str(folder)],
                            text=True, capture_output=True, check=False)
    # The flowing two-beat test intentionally samples a transient.
    require(result.returncode in ((0, 2) if flowing else (0,)), label + ": " + result.stderr)
    summary = json.loads(result.stdout)
    require(summary["cycles"] == 2 and summary["volume_max_drift_ml"] < 1.e-8, label)
    funcs = {n: hill(c, period) for n, c in chambers.items()}
    initial = {n: c["Vinit"] for n, c in chambers.items()}
    error = dict.fromkeys(NAMES, 0.)
    peak_v, peak_a = 0., 0.
    count = 0
    with path.with_suffix(".csv").open(newline="") as stream:
        for count, raw in enumerate(csv.DictReader(stream), 1):
            row = {k: float(v) for k, v in raw.items()}
            require(all(math.isfinite(x) for x in row.values()), label + ": nonfinite")
            t = count * period / STEPS
            require(abs(t - row["phase_s"]) < 1.e-12, "Phase misalignment")
            wall = {n: f(t) for n, f in funcs.items()}
            volume = {n: row["V_"+n] for n in NAMES}
            if not flowing:
                require(volume == initial, "Sealed chamber changed its volume")
            for kind in ("V", "A"):
                names = ("L"+kind, "R"+kind)
                require(abs(sum(volume[n] - initial[n] for n in names)) < 1.e-8,
                        "Non-hydraulic coupling transferred blood")
            qv = row["Q_Vlink"] if flowing else 0.
            qa = row["Q_Alink"] if flowing else 0.
            peak_v, peak_a = max(peak_v, abs(qv)), max(peak_a, abs(qa))
            q = dict(LV=qv, RV=-qv, LA=qa, RA=-qa)
            pressure = expected_pressure(heart, chambers, wall, volume, q)
            for n in NAMES:
                difference = abs(pressure[n] - row["P_"+n])
                require(difference < PRESSURE_LIMIT,
                        f"{label} {n} t={t:.12g} pressure error {difference:.10g} mmHg")
                error[n] = max(error[n], difference)
    require(count == STEPS, "Incomplete final beat")
    if flowing:
        require(peak_v > 1. and peak_a > .1, "Insufficient flow for coupling checks")
    print(json.dumps(dict(case=label, samples=count, peak_error_mmHg=error,
                          max_drift_ml=summary["volume_max_drift_ml"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    example = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    with TemporaryDirectory() as tmp:
        for case in ("sealed", "preload", "flow"):
            check(args.exe.resolve(), example, case, Path(tmp))
