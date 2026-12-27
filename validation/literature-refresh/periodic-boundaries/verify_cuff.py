"""Babbs wall and sampled Fourier pressure with a synthetic two-port cuff.

The independent state is transmural pressure. The production solver uses
stored volume. Requires NumPy and SciPy. No patient data or BP estimation.
"""
import argparse
import json
from math import exp, pi, sin
from pathlib import Path
import subprocess

import numpy as np
from scipy.integrate import solve_ivp

PERIOD, CYCLES, KNOTS = .75, 8, 64
A, B, V0 = .11, .03, .3
P0, PD, R = 95., 90., 8.
LIMITS = dict(pressure_mmhg=.02, volume_ml=.0002, flow_ml_s=.01, residual_ml=1e-8)


def pressure(t):
    # Babbs 2012, publisher Eq. 5, sampled uniformly over one cycle.
    phase = 2*pi*t/PERIOD
    return 100+14.4*(sin(phase)+.5*sin(2*phase)+.25*sin(3*phase))


TIMES = [PERIOD*i/KNOTS for i in range(KNOTS+1)]
PA = [pressure(t) for t in TIMES[:-1]] + [pressure(0)]


def configuration(steps, air):
    return dict(hr=80, steps_per_cycle=steps, max_cycles=CYCLES, integrator="rk4",
                modules=[dict(type="Cuff", start_s=.75, inflate_s=1.5, hold_s=.75,
                              deflate_s=2.25, peak_mmhg=150, air_ml=air),
                         dict(type="Pressure", name="up", P=100),
                         {"type": "CuffSegment", "name": "arm", "from": "up", "to": "down",
                          "V0": V0, "Pinit": P0, "R": R, "a": A, "b": B, "transmission": 1},
                         dict(type="Pressure", name="down", P=PD)],
                boundaries=[dict(name="up", kind="pressure", samples=list(zip(TIMES, PA)))])


def wall(p):
    # Publisher Eqs. 2a-b and 4a-b. Return V and dV/dPtm.
    if p < 0:
        v = V0*exp(A*p)
        return v, A*v
    z = exp(-B*p)
    return V0*(1+A/B*(1-z)), V0*A*z


VINIT = wall(P0)[0]


def observe(t, p, pa, air):
    v, compliance = wall(p)
    command = max(0., min(150., 100*(t-.75), (5.25-t)*150/2.25))
    cuff = command
    if air and command:
        cuff = max(0., (760+command)*air/(air+VINIT-v)-760)
    blood = p+cuff
    resistance = R*(VINIT/v)**2/2
    qi, qo = (pa-blood)/resistance, (blood-PD)/resistance
    return (qi-qo)/compliance, (pa, p, blood, cuff, v, qi, qo)


def independent(steps, air):
    # Restart the adaptive integrator at every interpolation and command knot.
    stride = steps//KNOTS
    p = P0
    expected = []
    for j in range(CYCLES*KNOTS):
        a, b = j*PERIOD/KNOTS, (j+1)*PERIOD/KNOTS
        k = j % KNOTS

        def forcing(t):
            return PA[k] + (PA[k+1]-PA[k])*(t-a)/(b-a)

        def rhs(t, y):
            return [observe(t, y[0], forcing(t), air)[0]]

        result = solve_ivp(rhs, (a, b), [p], method="DOP853", rtol=2e-11, atol=1e-11,
                           t_eval=np.linspace(a, b, stride+1)[1:])
        if not result.success:
            raise RuntimeError(result.message)
        for t, ptm in zip(result.t, result.y[0]):
            expected.append(observe(t, ptm, forcing(t), air)[1])
        p = result.y[0, -1]
    ref = np.array(expected)
    if not np.isfinite(ref).all() or not ref[:, 1].min() < 0 < ref[:, 1].max():
        raise ValueError("Both transmural pressure branches must be exercised")
    return ref


def compare(exe, root, steps, air, ref):
    folder = root/f"air-{air}-n-{steps}"
    folder.mkdir()
    case = folder/"arm.json"
    case.write_text(json.dumps(configuration(steps, air), indent=2)+"\n", encoding="utf8")
    summary = json.loads(subprocess.check_output([exe, case, "--out", folder/"out"], timeout=60))
    data = np.genfromtxt(folder/"out/arm.csv", delimiter=",", names=True)
    t = np.arange(1, CYCLES*steps+1)*PERIOD/steps
    if not np.array_equal(data["time_s"], t):
        raise ValueError("Native sample times differ")
    cols = ["P_up", "Ptm_arm", "P_arm", "cuff_mmhg", "V_arm", "Q_arm_in", "Q_arm_out"]
    native = np.column_stack([data[name] for name in cols])
    error = np.abs(native-ref).max(axis=0)
    if not np.isfinite(error).all():
        raise ValueError("Nonfinite native data")
    # Reconstruct every step's local and cumulative inventory from exported RK fluxes.
    net = (data["Mean_Q_arm_in"]-data["Mean_Q_arm_out"])*PERIOD/steps
    residual = max(abs(np.cumsum(net) - (data["V_arm"]-VINIT)).max(),
                   abs(np.diff(data["V_arm"], prepend=VINIT)-net).max(),
                   abs(net.sum()-summary["boundary_net_ml"]), summary["volume_max_residual_ml"])
    metrics = dict(pressure_mmhg=float(error[:4].max()), volume_ml=float(error[4]),
                   flow_ml_s=float(error[5:].max()), residual_ml=float(residual))
    print(air, steps, metrics, flush=True)
    return dict(air_ml=air, steps=steps, metrics=metrics,
                passed=all(0 <= x < LIMITS[key] for key, x in metrics.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    cases = []
    for air in (0, 180):
        ref = independent(8192, air)
        np.save(args.out/f"reference-air-{air}.npy", ref, allow_pickle=False)
        for n in (4096, 8192):
            cases.append(compare(exe, args.out, n, air, ref[8192//n-1::8192//n]))
    report = dict(source="https://doi.org/10.1186/1475-925X-11-56", limits=LIMITS,
                  scope="Wall and sampled forcing only. Synthetic cuff schedule and resistance.",
                  cases=cases)
    (args.out/"metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    if not all(c["passed"] for c in cases):
        raise SystemExit("Cuff numerical check failed")


if __name__ == "__main__":
    main()
