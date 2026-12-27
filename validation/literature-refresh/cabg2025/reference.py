"""Independent pressure-coordinate first-beat solutions for the conditional Fig. 5 cases."""
import argparse
import json
import math
from pathlib import Path
import tempfile

from avanzolini import INIT, NAMES, circuit
from common import ROOT, T, LEVELS, check, run, save_case, write
from loop import Assumptions, LAYERS, loss


def system(level, cfg):
    hyp = Assumptions()
    r, k, l = loss(level, hyp)   # CGS conversion vs the C++ SI module
    items = {d["name"]: d for d in cfg["modules"]}
    layers = [items[name] for name in LAYERS]
    fixed = all(d.get("resistance") == "fixed" for d in layers)
    initial = list(map(float, INIT)) + list(hyp.bed())
    for d in layers:
        initial += [d["Ptm1"], d["Ptm2"]]
    if level:
        initial.append(items["Zpa"]["Qinit"])

    def rhs(t, x, observe=False):
        base, ports = circuit(t, x[:12], T)
        dx = list(base)
        pl, pr, av, tv, rvot, mv = ports
        # Pressure states in the penetrating arteries and veins
        pa, pv = x[12:14]
        qin = x[-1] if level else (x[0]-pa)/r
        qout = (pv-x[4])/hyp.zpv
        dx[0] -= qin/.22
        dx[4] += qout/20
        dx.extend([0., 0.])
        da, dv = qin, -qout
        if observe:
            y = dict(zip(NAMES, x[:12]))
            y.update(P_LV=pl+.08*av, P_RV=pr+.0175*rvot, Q_AV=av, Q_RVOT=rvot,
                     Q_TV=tv, Q_MV=mv, P_PenA=pa, P_PenV=pv, Q_Zpa=qin, Q_Zpv=qout)
            for name in ("AO", "SA", "SV", "PA", "PD", "PV", "PenA", "PenV"):
                y["V_"+name] = items[name]["C"]*y["P_"+name]
        age = t % T
        el = .1+1.375*math.sin(math.pi*age/.427)**2 if age < .427 else .1
        for i, d in enumerate(layers):
            a, v = x[14+2*i:16+2*i]   # transmural pressures
            va = d["V1"]+d["C1"]*(a-d["Ptm1"])
            vv = d["V2"]+d["C2"]*(v-d["Ptm2"])
            # The constant law admits a signed mathematical continuation
            # for event localization only. Never divide by a collapsed volume.
            check(fixed or min(va, vv) > 0, "nonpositive layer volume")
            pim = (i+.5)*pl/3+7*el
            w1, w2 = (1., 1.) if fixed else ((va/d["V1"])**2, (vv/d["V2"])**2)
            flow_a = w1*(pa-a-pim)/d["R1"]
            flow_m = 4*w1*w2*(a-v)/(d["Rm"]*(3*w2+w1))
            flow_v = w2*(v+pim-pv)/d["R2"]
            dx.extend([(flow_a-flow_m)/d["C1"], (flow_m-flow_v)/d["C2"]])
            da -= flow_a
            dv += flow_v
            if observe:
                for suffix, value in (("a", (a+pim, va)), ("v", (v+pim, vv))):
                    name = d["name"]+"."+suffix
                    y["P_"+name], y["V_"+name] = value
                for key, value in zip(("in", "mid", "out"), (flow_a, flow_m, flow_v)):
                    y["Q_"+d["name"]+"."+key] = value
        dx[12], dx[13] = da/items["PenA"]["C"], dv/items["PenV"]["C"]
        if level:
            dx.append((x[0]-pa-r*qin-k*qin*abs(qin))/l)
        return y if observe else dx

    return initial, rhs


def compare(exe, temp, cfg, level):
    from scipy.integrate import solve_ivp
    import numpy as np
    x, rhs = system(level, cfg)
    grid = np.arange(1, 891)/1000.
    sol = solve_ivp(rhs, (0., T), x, method="Radau", rtol=2.e-10, atol=2.e-11,
                    t_eval=grid, max_step=.001)
    check(sol.success and sol.y.shape == (20+int(level > 0), 890), "Radau")
    expect = [rhs(t, v, True) for t, v in zip(sol.t, sol.y.T)]
    n = cfg["steps_per_cycle"]
    result = []
    for count in (n//2, n):
        data = {k: cfg[k] for k in ("hr", "integrator", "modules")}
        data.update(duration_s=T, total_steps=count, sample_every=count//890)
        path = save_case(temp, "startup", data)
        summary, rows = run(exe, path, temp/"native", "--energy")
        check(len(rows) == 890 and max(abs(row["time_s"]-t) for row, t in zip(rows, grid)) < 1.e-14,
              "output schedule")
        check(set(expect[0]) == {k for k in rows[0] if k.startswith(("P_", "V_", "Q_"))},
              "full state coverage")
        check(summary["volume_max_residual_ml"] < 1.e-7 and
              summary["energy"]["max_stage_error_w"] < 1.e-9, "startup balance")
        for key in sorted(expect[0]):
            error = np.array([r[key]-b[key] for r, b in zip(rows, expect)])
            check(np.isfinite(error).all(), key)
            peak = float(max(abs(error)))
            bound = .001 if key == "Q_Zpa" else {"P": .02, "V": .01, "Q": .2}[key[0]]
            result.append(dict(reduction=level, n=count, samples=len(rows), field=key,
                               time_s=float(grid[abs(error).argmax()]), maximum=peak,
                               rms=float(np.sqrt(np.mean(error**2))), limit=bound,
                               passed=int(peak <= bound)))
        tested = [r for r in result if r["n"] == count]
        print(level, count, sum(a["passed"] for a in tested), "/", len(tested),
              "max errors P/V/Q/Zpa", *(max(a["maximum"] for a in tested if a["field"].startswith(k))
                                       for k in ("P_", "V_", "Q_", "Q_Zpa")), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--input", type=Path, default=ROOT/"loop/cases")
    parser.add_argument("--out", type=Path, default=ROOT/"loop/reference.csv")
    args = parser.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for level in LEVELS:
            cfg = json.loads((args.input/f"level_{level}.json").read_text(encoding="utf-8"))
            rows.extend(compare(args.exe.resolve(), Path(tmp), cfg, level))
    write(args.out, rows)


if __name__ == "__main__":
    main()
