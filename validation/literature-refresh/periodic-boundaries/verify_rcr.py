"""Independent high-precision periodic RCR test. Python standard library only."""
import argparse
import csv
from decimal import Decimal as D, localcontext
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

FLOW = [(0, 1), (.125, 10), (.375, 14), (.625, -2), (.875, 1), (1, 1)]
PRESSURE = [(0, 5), (.25, 7), (.75, 4), (1, 5)]
WALL = [(0,-3), (.1875,4), (.6875,-1), (1,-3)]
INJECTION = [(0,2), (.0625,-4), (.3125,6), (.8125,1), (1,2)]
ZERO = [(0,0),(1,0)]
RP, RD = D(".25"), D(2)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sample(points, t):
    for (a, x), (b, y) in zip(points, points[1:]):
        if D(a) <= t <= D(b):
            return D(x) + (D(y)-D(x))*(t-D(a))/(D(b)-D(a))
    raise ValueError("time outside period")


def reference(tau, steps, start_volume=None, cycles=0, wall=ZERO, injection=ZERO):
    """Independent particular solution for the combined forcing on each interval."""
    with localcontext() as ctx:
        ctx.prec = 50
        knots = sorted({D(t) for t, _ in FLOW + PRESSURE + wall + injection})
        drive = [sample(PRESSURE,t)-sample(wall,t)+RD*(sample(FLOW,t)+sample(injection,t)) for t in knots]
        def lifted(t):
            return sample(wall,t)+RP*sample(FLOW,t)

        def propagate(pc, j, t):
            dt = t-knots[j]
            gradient = (drive[j+1]-drive[j])/(knots[j+1]-knots[j])
            particular = drive[j]-tau*gradient
            return particular + gradient*dt + (pc-particular)*(-dt/tau).exp()

        offset, mean = D(0), D(0)
        for j, right in enumerate(knots[1:]):
            offset = propagate(offset, j, right)
            left = knots[j]
            mean += (right-left)*(drive[j]+drive[j+1]+lifted(left)+lifted(right))/2
        initial = offset/(1-(-1/tau).exp())
        expected = dict(periodic_volume_at_zero_ml=float(5+(initial-1)*tau/RD),
                        periodic_inlet_mean_mmhg=float(mean),
                        periodic_inlet_endpoint_mmhg=float(initial+lifted(D(0))),
                        asymptotic_to_cyclic_mean_ratio=float(1/((1/tau).exp()-1)))
        if start_volume is not None:
            # Independent finite-time solution. Integrating the capacitor
            # equation expresses the beat mean via the net stored volume.
            pc = 1+(D(start_volume)-5)*RD/tau
            means = []
            for _ in range(cycles):
                p0 = pc
                for j, right in enumerate(knots[1:]):
                    pc = propagate(pc,j,right)
                means.append(mean-tau*(pc-p0))  # T=1 s
            return dict(endpoint_transient_mmhg=float(pc-initial),
                        continuous_mean_gap_mmhg=float(mean-means[-1]),
                        continuous_mean_change_mmhg=float(means[-1]-means[-2]),
                        endpoint=float(pc+lifted(D(0))))
        pc, j, values = initial, 0, []
        for i in range(1, steps+1):
            t = D(i)/steps
            while t > knots[j+1]:
                pc = propagate(pc, j, knots[j+1])
                j += 1
            u = propagate(pc, j, t)
            q, pd = sample(FLOW, t), sample(PRESSURE, t)
            pressure = u+sample(wall,t)
            values.append([float(x) for x in (t, pressure+RP*q, q, pd, pressure, 5+(u-1)*tau/RD, (pressure-pd)/RD)])
        return expected, values


def config(tau, method, steps):
    return dict(hr=60, steps_per_cycle=steps, max_cycles=2, integrator=method, modules=[
        dict(type="Junction", name="inlet", Qsource=-10),
        {"type": "RCR", "name": "wk", "from": "inlet", "to": "outlet",
         "Rp": float(RP), "Rd": float(RD), "C": float(tau/RD), "V0": 5, "Vinit": 14, "Pext": 1},
        dict(type="Pressure", name="outlet", P=-20)],
        boundaries=[dict(name="inlet", kind="flow", samples=FLOW),
                    dict(name="outlet", kind="pressure", samples=PRESSURE)])


def run(exe, directory, cfg, initialize):
    directory.mkdir()
    case = directory/"case.json"
    case.write_text(json.dumps(cfg, indent=2)+"\n", encoding="utf8")
    cmd = [exe, case, "--diagnostics", "--out", directory/"out"]
    if initialize:
        cmd.append("--rcr-periodic-init")
    p = subprocess.run(cmd, capture_output=True, timeout=30)
    require(p.returncode in (0, 2), p.stderr.decode(errors="replace"))
    data = json.loads(p.stdout)
    require((p.returncode == 0) == data["converged"], "exit code")
    require(data.get("rcr_periodic_initialization", False) == initialize, "initialization flag")
    require((directory/"out/case.json").read_bytes() == p.stdout, "stdout")
    with (directory/"out/case.csv").open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == cfg["steps_per_cycle"], "sample count")
    return data, rows


def score(exe, directory, tau, method, steps):
    data, rows = run(exe, directory, config(tau, method, steps), True)
    expected, values = reference(tau, steps)
    wk = data["diagnostics"]["rcr_periodicity"]
    require(data["cycles"] == 2, "unexpected stopping cycle")
    analytic = {key:abs(wk[key]-target) for key, target in expected.items()}
    analytic["volume_initial_ml"] = abs(data["volume_initial_ml"]-expected["periodic_volume_at_zero_ml"])
    require(all(x < 1e-9 for x in analytic.values()), analytic)
    names = ["phase_s", "P_inlet", "Q_wk.in", "P_outlet", "P_wk", "V_wk", "Q_wk.out"]
    errors = {}
    for k, name in enumerate(names):
        diff = [abs(float(row[name])-ref[k]) for ref, row in zip(values, rows)]
        require(all(map(math.isfinite, diff)), name)
        errors[name] = max(diff)
    require(errors["phase_s"] < 1e-14 and errors["Q_wk.in"] < 1e-8 and errors["P_outlet"] < 1e-9, errors)
    # The time grid supplied to the user omits internal knot substeps.
    # Independently integrate the prescribed inlet on every output interval.
    knots = sorted({D(t) for t, _ in FLOW + PRESSURE})
    volume_errors = []
    for i, row in enumerate(rows):
        a, b = D(i)/steps, D(i+1)/steps
        cuts = [a, *(t for t in knots if a < t < b), b]
        volume = D(0)
        for left, right in zip(cuts, cuts[1:]):
            q = sample(FLOW, right)
            if method == "rk4":
                q = (q+sample(FLOW, left))/2
            volume += (right-left)*q
        volume_errors.append(abs(float(row["Mean_Q_wk.in"])/steps - float(volume)))
    require(all(e < 1e-9 for e in volume_errors), "prescribed flow volume")
    errors["inlet_step_ml"] = max(volume_errors)
    require(0 <= data["volume_max_drift_ml"] < 1e-8, "volume balance")
    # CSV starts after step one. Check all observable increments and the
    # full two-beat inventory independently of the solver's drift metric.
    first = previous = float(rows[0]["V_wk"])
    total = 0.
    balances = []
    for row in rows[1:]:
        exchange = (float(row["Mean_Q_wk.in"])-float(row["Mean_Q_wk.out"]))/steps
        total += exchange
        v = float(row["V_wk"])
        balances.extend((abs(v-previous-exchange), abs(v-first-total)))
        previous = v
    balances.append(abs(previous-data["volume_initial_ml"]-data["boundary_net_ml"]))
    require(all(x < 1e-8 for x in balances), "exported volume balance")
    errors["inventory_ml"] = max(balances)
    require(abs(wk["inlet_endpoint_abs_error_mmhg"] -
                abs(float(rows[-1]["P_inlet"])-values[-1][1])) < 1e-9, "endpoint error")
    return dict(tau_over_T=float(tau), method=method, steps=steps, errors=errors, analytic=analytic,
                drift_ml=data["volume_max_drift_ml"], exit=0 if data["converged"] else 2)


def four_inputs(exe, root):
    """Four independent grids. Compare cold and analytic starts for both integrators."""
    results = []
    for tau in map(D, (".5","3","20")):
        steps = 127
        exact, values = reference(tau,steps,wall=WALL,injection=INJECTION)
        cold = reference(tau,steps,14,7,wall=WALL,injection=INJECTION)
        for method in ("backward_euler", "rk4"):
            cfg = config(tau,method,steps)
            cfg.update(min_cycles=7,max_cycles=7)
            cfg["boundaries"] += [dict(name="wk",kind="reference",samples=WALL),
                                  dict(name="wk",kind="injection",samples=INJECTION)]
            for init in (False,True):
                data, rows = run(exe,root/f"four-{tau}-{method}-{init}",cfg,init)
                wk = data["diagnostics"]["rcr_periodicity"]
                end = float(rows[-1]["P_inlet"])
                expected = dict(exact)
                if init:
                    expected.update(endpoint_transient_mmhg=0, continuous_mean_gap_mmhg=0,
                                    continuous_mean_change_mmhg=0, endpoint_numerical_error_mmhg=end-values[-1][1])
                else:
                    expected.update(cold)
                    expected["endpoint_numerical_error_mmhg"] = end-expected.pop("endpoint")
                diff = max(abs(wk[k]-x) for k,x in expected.items())
                require(diff < 1e-9 and data["volume_max_drift_ml"] < 1e-8 and data["cycles"] == 7,
                        (method,tau,init,diff))
                full = None
                if init:
                    full = max(abs(float(row["P_inlet"])-value[1]) for row,value in zip(rows,values))
                    require(full < (2e-6 if method=="rk4" else .25), (method,tau,full))
                results.append(dict(tau_over_T=float(tau),method=method,initialized=init,
                                    analytic_max_abs=diff, drift_ml=data["volume_max_drift_ml"],
                                    periodic_wave_error_mmhg=full))
    return results


def separate_errors(exe, root):
    results = []
    for tau in map(D, (".5","3","6","20")):
        for vinit in (5, int(5+40*tau/RD)):
            for method in ("backward_euler", "rk4"):
                cfg = config(tau, method, 73)
                cfg.update(min_cycles=7, max_cycles=7)
                cfg["modules"][1]["Vinit"] = vinit
                data, rows = run(exe, root/f"transient-{tau}-{method}-{vinit}", cfg, False)
                require(data["cycles"] == 7, "unexpected projection beat")
                wk = data["diagnostics"]["rcr_periodicity"]
                exact = reference(tau, 73, vinit, 7)
                endpoint = float(rows[-1]["P_inlet"])
                exact["endpoint_numerical_error_mmhg"] = endpoint-exact.pop("endpoint")
                diff = max(abs(wk[key]-value) for key, value in exact.items())
                require(diff < 1e-9, (wk, exact))
                require((vinit == 5) == (wk["continuous_mean_change_mmhg"]>0), "mean change sign")
                require(abs(wk["continuous_mean_gap_mmhg"] -
                            wk["asymptotic_to_cyclic_mean_ratio"]*wk["continuous_mean_change_mmhg"]) < 1e-9,
                        "Pfaller mean ratio")
                reconstructed = wk["endpoint_transient_mmhg"] + wk["endpoint_numerical_error_mmhg"]
                require(abs(reconstructed-(endpoint-wk["periodic_inlet_endpoint_mmhg"])) < 1e-9,
                        "endpoint decomposition")
                results.append(dict(tau_over_T=float(tau), method=method, vinit_ml=vinit,
                                    max_abs_difference_mmhg=diff, **{k:wk[k] for k in exact}))
    return results


def verify(exe, root):
    results = []
    for tau in map(D, [".5", "3", "6"]):
        for method in ("backward_euler", "rk4"):
            rk = method == "rk4"
            group = [score(exe, root/f"{method}-{tau}-{n}", tau, method, n) for n in (32, 64, 128)]
            e = [case["errors"]["P_inlet"] for case in group]
            require(e[-1] < (2e-6 if rk else .2), (tau, method, e))
            for a, b in zip(e, e[1:]):
                if a > 1e-8:
                    require(b <= a/2**(3.5 if rk else .85), (tau, method, e))
            print(f"tau/T={tau} {method}: max inlet pressure error {e}")
            results.extend(group)
            off = [score(exe, root/f"{method}-{tau}-{n}", tau, method, n) for n in (31, 67, 127)]
            err = [case["errors"]["P_inlet"] for case in off]
            require(err[0] > err[1] > err[2] and err[2] < (2e-6 if rk else .2), (tau, method, err))
            print(f"tau/T={tau} {method}: off-grid errors {err}")
            results.extend(off)

    # A slow load can pass a conventional adjacent-beat threshold early.
    cfg = config(D(20), "rk4", 128)
    cfg.update(tol=.01, max_cycles=200)
    slow = {}
    for mode in ("cold", "periodic"):
        data, rows = run(exe, root/mode, cfg, mode == "periodic")
        wk = data["diagnostics"]["rcr_periodicity"]
        require(data["converged"] and data["beat_error"] < .01, mode)
        slow[mode] = dict(cycles=data["cycles"], beat_error=data["beat_error"],
                          endpoint_transient_mmhg=wk["endpoint_transient_mmhg"],
                          endpoint_numerical_error_mmhg=wk["endpoint_numerical_error_mmhg"],
                          inlet_endpoint_error_mmhg=wk["inlet_endpoint_abs_error_mmhg"])
    require(slow["cold"]["inlet_endpoint_error_mmhg"] > .1, "expected residual transient")
    require(slow["periodic"]["inlet_endpoint_error_mmhg"] < 1e-8, "periodic initial condition")
    print("Slow-load demonstration", slow)
    receipt = dict(source="https://doi.org/10.1007/s10439-021-02796-x",
                   scope="Synthetic linear three-element Windkessel with prescribed flow and distal pressure",
                   grid=results, slow=slow, decomposition=separate_errors(exe, root),
                   four_inputs=four_inputs(exe, root))
    (root/"metrics.json").write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        verify(args.exe.resolve(strict=True), args.out)
    else:
        with TemporaryDirectory() as temp:
            verify(args.exe.resolve(strict=True), Path(temp))
