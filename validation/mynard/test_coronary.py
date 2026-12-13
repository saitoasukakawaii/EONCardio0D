"""Check T17-T19 independently from the final-beat CSV, using only stdlib."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

DEPTHS = {"Epi": 1/6, "Mid": 1/2, "Endo": 5/6}


def check(value, target, tol, tag):
    error = abs(value-target)
    if not error <= tol:
        raise AssertionError(f"{tag}: got {value}, expected {target} within {tol}")
    return error


def analytic():
    # Sealed, constant-elastance heart. The total cavity volume is 552 mL.
    # Esep=3, E_L=3/4 and E_R=3/7. Solve the two ventricular equations:
    # PL=68+PR/4 and PR=1/2+180/7+PL/7 (including ppc=0.5).
    pl = (68 + (0.5 + 180/7)/4)/(1-1/28)
    pr = .5 + 180/7 + pl/7
    cfg = {"hr": 75, "integrator": "rk4", "steps_per_cycle": 500,
           "max_cycles": 2, "tol": 1e-8, "modules": []}
    modules = cfg["modules"]
    for name, v, v0, e in [("LV", 100, 10, 1), ("RV", 100, 40, .5),
                           ("LA", 60, 3, .1), ("RA", 70, 7, .08)]:
        modules.append(dict(type="Chamber", name=name, activation="mynard",
                            Vinit=v, V0=v0, Ep=e, Ea=0, Ks=0, kappa=2, muAV=0,
                            start=0, tau1=.2, tau2=.36, m1=1.32, m2=21.9))
    modules.extend([dict(type="MynardHeart", name="Heart", la="LA", lv="LV", ra="RA",
                         rv="RV", Kpc=.5, Phi=40, Vpc0=552, Vextra=222),
                    dict(type="Pressure", name="A", P=100),
                    dict(type="Pressure", name="V", P=5)])
    q = 95/(26.4+22+11)
    expected = {"P_LV": pl, "P_RV": pr, "Ppc_Heart": .5}
    for wall, depth, surface, cavity, sip in [
            ("LV", .85, .5, pl, 8.2*pl/90),
            ("RV", .25, .5, pr, 8.2*pr/60),
            ("septum", .35, pr, pl, 8.2*pl/90)]:
        pim = surface*(1-depth) + cavity*depth + sip
        pa, pv = 100-q*26.4, 5+q*11
        name = "bed"+wall
        modules.append({"type": "CoronaryLayer", "name": name, "from": "A",
                        "to": "V", "heart": "Heart", "wall": wall, "depth": depth,
                        "alpha": 8.2, "C1": .02, "C2": .05, "V1": .834, "V2": 2.667,
                        "R1": 26.4, "Rm": 22, "R2": 11, "Ptm1": pa-pim, "Ptm2": pv-pim})
        expected.update({"P_"+name+".a": pa, "P_"+name+".v": pv,
                         "V_"+name+".a": .834, "V_"+name+".v": 2.667})
        for port in ("in", "mid", "out"):
            expected["Q_"+name+"."+port] = q
    return cfg, expected


def solve(exe, path, out, n):
    proc = subprocess.run([str(exe), str(path), "--out", str(out)],
                          stdout=subprocess.PIPE, text=True, timeout=300)
    if proc.returncode not in (0, 2):
        proc.check_returncode()
    summary = json.loads(proc.stdout)
    print(path.name, summary, flush=True)
    check(summary["volume_max_drift_ml"], 0, 1e-7, "mass balance")
    with (out/(path.stem + ".csv")).open(newline="") as f:
        rows = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]
    if len(rows) != n or not all(math.isfinite(v) for r in rows for v in r.values()):
        raise AssertionError("Invalid waveform")
    if not summary["converged"] or proc.returncode:
        for key in rows[0]:
            if key.startswith("V_"):
                series = [r[key] for r in rows]
                print(key, "min, max, end", min(series), max(series), series[-1])
        raise AssertionError("Beat convergence criterion not reached")
    return rows, summary


def check_layers(data, summary):
    # Independently reconstruct the transmural law, all three hydraulic
    # relations, and the conservative increments at the two common ports.
    dt = summary["dt_s"]
    totals = {name: [0., 0., 0.] for name in DEPTHS}
    previous, starts = {}, {}
    max_p = max_q = max_dv = 0.
    v0 = 71+136+67+172+136+730+73.7+158 + 3*(.834+2.667)
    check(summary["volume_initial_ml"], v0, 1e-8, "initial volume")
    for i, r in enumerate(data, 1):
        check(r["phase_s"], i*.8/len(data), 1e-12, "beat phase")
        check(sum(v for k, v in r.items() if k.startswith("V_")), v0, 1e-7, "inventory")
        ppc, pl = r["Ppc_Heart"], r["P_LV"]
        sip = 8.2*pl/(r["V_LV"]-10)
        net = {"SA": r["Mean_Q_AV"]-r["Mean_Q_systemic"],
               "SV": r["Mean_Q_systemic"]-r["Mean_Q_return"]}
        for name, depth in DEPTHS.items():
            va, vv = r["V_"+name+".a"], r["V_"+name+".v"]
            if min(va, vv) <= 0:
                raise AssertionError("Nonpositive volume in "+name)
            pim = ppc*(1-depth) + pl*depth + sip
            pa, pv = r["P_"+name+".a"], r["P_"+name+".v"]
            for p, tm in [(pa, 48+(va-.834)/.004), (pv, 12+(vv-2.667)/.012)]:
                max_p = max(max_p, check(p-pim, tm, 1e-8, name+" T17"))
            wa, wv = (.834/va)**2, (2.667/vv)**2
            flux = [(r["P_SA"]-pa)/(26.4*wa), (pa-pv)/(22*(.75*wa+.25*wv)),
                    (pv-r["P_SV"])/(11*wv)]
            means = []
            for j, port in enumerate(("in", "mid", "out")):
                col = "Q_"+name+"."+port
                max_q = max(max_q, check(r[col], flux[j], 1e-8, col+" T18/T19"))
                means.append(r["Mean_"+col])
                totals[name][j] += dt*means[-1]
            net[name+".a"], net[name+".v"] = means[0]-means[1], means[1]-means[2]
            net["SA"] -= means[0]
            net["SV"] += means[2]
        for node, rate in net.items():
            v = r["V_"+node]
            # The first accepted endpoint has no preceding sample in the CSV.
            if node not in previous:
                starts[node] = v-dt*rate
            else:
                max_dv = max(max_dv, check(v-previous[node], dt*rate, 1e-9, node+" balance"))
            previous[node] = v
    for layer, (qi, qm, qo) in totals.items():
        for suffix, change in [(".a", qi-qm), (".v", qm-qo)]:
            key = layer+suffix
            check(previous[key]-starts[key], change, 1e-8, key+" beat balance")
            check(change, 0, 1e-3, key+" net change over final beat")
        if min(qi, qm, qo) <= 0:
            raise AssertionError("Expected positive net perfusion in "+layer)
        minima = [min(row["V_"+layer+port] for row in data) for port in (".a", ".v")]
        print(layer, "mL/beat in, mid, out", qi, qm, qo, "min volumes", *minima)
    print("cycles", summary["cycles"], "max errors (mmHg, mL/s, mL)", max_p, max_q, max_dv,
          "global drift (mL)", summary["volume_max_drift_ml"])


def main(exe, out):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        cfg, expected = analytic()
        path = root/"static.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        rows, summary = solve(exe, path, root/"out", 500)
        for row in rows:
            for k, target in expected.items():
                check(row[k], target, 1e-8, k)
        check(summary["boundary_net_ml"], 0, 1e-8, "reservoir balance")
        print("Sealed-heart LV, RV and septal pressure checks passed")
        rows, summary = solve(exe, Path(__file__).with_name("coronary.yaml"), out or root/"out", 10000)
        check_layers(rows, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    main(args.exe.resolve(), args.out)
