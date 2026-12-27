"""Exact signed Riccati solutions for geometric stenoses. Synthetic units checks."""
import argparse
import csv
import json
import math
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

UNIT = 133.322e-6
START = -.5
BETA = math.sqrt(.75)
ANGLE = math.atan((START-.5)/BETA)
ZERO = (math.atan(-.5/BETA)-ANGLE)/BETA


def exact(t):
    """u' = 1-u-u|u|, u(0)=-1/2. Solve either side of the reversal."""
    if t <= ZERO:
        return .5+BETA*math.tan(ANGLE+BETA*t)
    root = (math.sqrt(5)-1)/2
    z = math.exp(-math.sqrt(5)*(t-ZERO))
    return root*(1-z)/(1+root*z/(1+root))


def case(rng, direction):
    # Use centimetres, grams and seconds in the reference calculation.
    d, length = rng.uniform(.16, .65), rng.uniform(.12, 1.5)
    fraction = rng.uniform(.25, .92)
    rho, mu = rng.uniform(1., 1.1), rng.uniform(.026, .05)
    series = rng.choice((0., rng.uniform(.02, 5.)))
    a = math.pi*d**2/4
    ds = d*(1-fraction)
    ratio = a/(math.pi*ds**2/4)
    kv = 32*(.83*length+1.64*ds)*ratio**2/d
    r = series+4*kv*mu/(math.pi*d**3)/1333.22
    k = .5*rho*1.52*(ratio-1)**2/a**2/1333.22
    l = 1.2*rho*length/a/1333.22
    # Scale pressure, time and flow so every test crosses q=0.
    scale = direction*r/k
    head = scale*r
    st = {"type": "Stenosis", "name": "s", "from": "a", "to": "b",
          "length_m": length/100, "diameter_m": d/100, "diameter_reduction": fraction,
          "density_kg_m3": rho*1000, "viscosity_pa_s": mu/10, "Qinit": scale*START}
    if series:
        st["R_series"] = series
    cfg = dict(hr=60., total_steps=320, duration_s=4*l/r,
               modules=[dict(type="Pressure", name="a", P=head), st,
                        dict(type="Pressure", name="b", P=0.)])
    return cfg, scale, l


def test(exe, count):
    rng = Random(198805)
    worst = {"rk4": 0., "backward_euler": 0.}
    with TemporaryDirectory() as folder:
        path = Path(folder)/"reversal.json"
        dest = Path(folder)/"out"
        for i in range(count):
            cfg, scale, inertia = case(rng, (-1)**i)
            n = cfg["total_steps"]
            h = 4/n
            for method in worst:
                cfg["integrator"] = method
                path.write_text(json.dumps(cfg), encoding="utf-8")
                p = subprocess.run([exe, path, "--energy", "--out", dest], text=True,
                                   capture_output=True, timeout=30)
                if p.returncode:
                    raise AssertionError(p.stderr)
                with (dest/"reversal.csv").open(newline="", encoding="utf-8") as stream:
                    q = [float(a["Q_s"])/scale for a in csv.DictReader(stream)]
                if len(q) != n or not q[0] < 0 < q[-1] or not all(map(math.isfinite, q)):
                    raise AssertionError("missing reversal")
                u = START
                for j, v in enumerate(q, 1):
                    if method == "rk4":
                        u = exact(j*h)
                    else:
                        z = u+h
                        u = 2*z/(1+h+math.sqrt((1+h)**2+4*h*abs(z)))
                    worst[method] = max(worst[method], abs(v-u))
                ledger = json.loads(p.stdout)["energy"]
                if method == "rk4":
                    # Only five outputs. A 64-fold coarser integration mesh
                    # would miss the signed solution at the first output.
                    path.write_text(json.dumps(dict(cfg, total_steps=5, rk4_substeps=64)),
                                    encoding="utf-8")
                    dec = subprocess.run([exe, path, "--energy", "--out", dest], text=True,
                                         capture_output=True, timeout=30, check=True)
                    parsed = json.loads(dec.stdout)
                    with (dest/"reversal.csv").open(newline="", encoding="utf-8") as stream:
                        sub = [float(a["Q_s"])/scale for a in csv.DictReader(stream)]
                    if not (len(sub) == parsed["samples"] == 5 and parsed["rk4_substeps"] == 64
                            and parsed["energy"]["substeps"] == n and
                            all(abs(a-b) < 1.e-11 for a, b in zip(sub, q[63::64]))):
                        raise AssertionError((i, sub, "RK4 subdivisions"))
                unit = UNIT*inertia*scale*scale
                if not (ledger["hydraulic_loss_j"] > 0 and
                        abs(ledger["initial_j"]/unit-.5*START**2) < 1.e-12 and
                        abs(ledger["final_j"]/unit-.5*u*u) < 1.e-8 and
                        abs(ledger["accounted_error_j"]/unit) < 1.e-7):
                    raise AssertionError((i, method, "energy"))
        for key, value in (("diameter_reduction", 0), ("diameter_reduction", 90), ("R_series", -.01),
                           ("diameter_m", 0.), ("length_m", -1.), ("viscosity_pa_s", 0), ("K", 1)):
            bad, _, _ = case(rng, 1)
            bad["modules"][1][key] = value
            path.write_text(json.dumps(bad), encoding="utf-8")
            p = subprocess.run([exe, path, "--out", dest], capture_output=True, timeout=30)
            if p.returncode != 1 or not p.stderr:
                raise AssertionError((key, value, "invalid parameters accepted"))
    if worst["rk4"] > 2.e-7 or worst["backward_euler"] > 1.e-11:
        raise AssertionError(worst)
    print(count*3, "signed stenosis runs including subdivisions, max dimensionless flow errors", worst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args()
    test(args.exe.resolve(), args.count)
