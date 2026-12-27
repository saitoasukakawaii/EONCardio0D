"""Uniform tube against manual RCL and independent SI state propagation."""
import argparse
import json
import math
from pathlib import Path
import subprocess

import numpy as np
from scipy.linalg import expm
import yaml

PA = 133.322
HERE = Path(__file__).resolve().parent


def parameters(g):
    # Independent SI calculation uses the cross section as primary quantity.
    area = math.pi*g["radius_m"]**2
    length = g["length_m"]
    r = 8*math.pi*g["viscosity_pa_s"]*length/area**2
    l = g["density_kg_m3"]*length/area
    c = 1.5*area*length*g["radius_m"]/(g["young_pa"]*g["wall_m"])
    return r, l, c, area*length


def manual(g):
    r, l, c, volume = parameters(g)
    v0 = volume-PA*c*g["Pref"]
    initial = v0+PA*c*(g["Pinit"]-g["Pext"])
    return {"name": "tube", "type": "RCL", "from": "a", "to": "b", "Pext": g["Pext"],
            "V0": v0*1e6, "Vinit": initial*1e6, "Qinit": g["Qinit"],
            "R": r/PA/1e6, "L": l/PA/1e6, "C": c*PA*1e6}


def reference(cfg):
    # State [intraluminal pressure, axial flow, upstream pressure, ramp, 1].
    # Integrate the linear SI system across one step with a matrix exponential.
    g = cfg["modules"][2]
    r, l, c, volume = parameters(g)
    h = 1/cfg["steps_per_cycle"]
    feed = cfg["modules"][1]["R"]*PA*1e6
    matrix = np.zeros((5, 5))
    matrix[0, :3] = [-1/(feed*c), -1/c, 1/(feed*c)]
    matrix[1, :] = [1/l, -r/l, 0, 0, -cfg["modules"][3]["P"]*PA/l]
    matrix[2, 3] = 1
    propagator = expm(h*matrix)
    wave = cfg["boundaries"][0]["samples"]
    x = np.array([g["Pinit"]*PA, g["Qinit"]*1e-6, wave[0][1]*PA, 0., 1.])
    for _ in range(2):
        rows = []
        for (a, u), (b, v) in zip(wave, wave[1:]):
            if (b-a) != round((b-a)/h)*h:
                raise ValueError("Reference requires grid-aligned knots")
            x[2:4] = [u*PA, (v-u)*PA/(b-a)]
            for _ in range(round((b-a)/h)):
                x = propagator @ x
                rows.append([x[0]/PA, (volume+c*(x[0]-(g["Pref"]+g["Pext"])*PA))*1e6, x[1]*1e6])
    return np.array(rows)


def run(exe, folder, cfg):
    folder.mkdir()
    case = folder/"tube.json"
    case.write_text(json.dumps(cfg, indent=2)+"\n", encoding="utf8")
    p = subprocess.run([exe, case, "--out", folder/"out"], capture_output=True, timeout=20)
    if p.returncode not in (0, 2):
        raise RuntimeError(p.stderr.decode(errors="replace"))
    info = json.loads(p.stdout)
    if info["cycles"] != 2 or not 0 <= info["volume_max_drift_ml"] < 1e-8:
        raise ValueError("Incorrect beat count or inventory")
    data = np.genfromtxt(folder/"out/tube.csv", delimiter=",", names=True)
    steps = cfg["steps_per_cycle"]
    if not np.array_equal(data["phase_s"], np.arange(1, steps+1)/steps):
        raise ValueError("Unexpected sample times")
    # The last beat CSV omits its initial state. Start the balance at row one.
    net = (data["Mean_Q_feed"][1:]-data["Mean_Q_tube"][1:])/steps
    v = data["V_a"]
    balances = [abs(np.diff(v)-net).max(), abs(v[1:]-v[0]-np.cumsum(net)).max(),
                abs(v[-1]-info["volume_initial_ml"]-info["boundary_net_ml"]), info["volume_max_drift_ml"]]
    if not all(0 <= x < 1e-8 for x in balances):
        raise ValueError(("Volume balance", balances))
    return np.column_stack([data[k] for k in ("P_a", "V_a", "Q_tube")]), float(max(balances))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    cfg = yaml.safe_load((HERE/"vessel.yaml").read_text(encoding="utf8"))
    cfg.update(max_cycles=2, tol=1e-12)
    results = []
    g = cfg["modules"][2]
    for method in ("backward_euler", "rk4"):
        errors = []
        for steps in (512, 1024, 2048):
            cfg.update(integrator=method, steps_per_cycle=steps)
            direct, residual = run(exe, args.out/f"{method}-{steps}", cfg)
            modules = cfg["modules"].copy()
            modules[2] = manual(g)
            expanded, other = run(exe, args.out/f"{method}-{steps}-manual", dict(cfg, modules=modules))
            gap = np.abs(direct-expanded).max(axis=0)
            error = np.abs(direct-reference(cfg)).max(axis=0)
            if not np.all(gap < 1e-8) or not np.isfinite(error).all():
                raise ValueError((gap, error))
            errors.append(error)
            results.append(dict(method=method, steps=steps, manual_max=gap.tolist(), si_max=error.tolist(),
                                inventory_ml=max(residual, other)))
            print(method, steps, "RCL", gap, "SI", error)
        order = 3.5 if method == "rk4" else .85
        for coarse, fine in zip(errors, errors[1:]):
            if not np.all(fine < coarse) or not np.all(fine <= coarse/2**order):
                raise ValueError(("Insufficient observed order", method, coarse, fine))
    report = dict(source="https://doi.org/10.1007/s13239-024-00765-8", scope="Appendix C only",
                  columns=["pressure_mmhg", "volume_ml", "flow_ml_s"], manual=manual(g), results=results)
    (args.out/"metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
