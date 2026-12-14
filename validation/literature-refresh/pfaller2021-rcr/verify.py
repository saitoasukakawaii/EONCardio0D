"""Pfaller et al. (2021), equations 13–15: pure RCR step-response audit.

Independent closed-form continuum and backward Euler references. The
three time constants and pressure/flow values below are controlled
synthetic inputs, not parameters digitized from patient-specific cases.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess

Q = 5.0
RP = 0.2
RD = 2.0
PC0 = 2.0
T = 1.0
TAUS = (0.5, 3.0, 6.0)
GRIDS = (100, 200, 400)


def configuration(tau, steps):
    c = tau / RD
    return {
        "title": "Pfaller 2021 Eq 15 controlled RCR",
        "hr": 60, "integrator": "backward_euler",
        "steps_per_cycle": steps, "min_cycles": 2, "max_cycles": 2, "tol": 1e-12,
        "modules": [
            {"type": "Junction", "name": "inlet", "Qsource": Q},
            {"type": "RCR", "name": "wk", "from": "inlet", "to": "outlet",
             "Rp": RP, "Rd": RD, "C": c, "Vinit": c * PC0},
            {"type": "Pressure", "name": "outlet", "P": 0},
        ],
    }


def oracle(tau, steps, n):
    h = T / steps
    pc_inf = Q * RD
    exact = pc_inf + (PC0-pc_inf)*math.exp(-n*h/tau)
    discrete = pc_inf + (PC0-pc_inf)*math.exp(-n*math.log1p(h/tau))
    return exact, discrete


def verify_run(exe, root, tau, steps):
    directory = root / f"tau-{tau:g}-steps-{steps}"
    directory.mkdir()
    case = directory / "case.json"
    case.write_text(json.dumps(configuration(tau, steps), indent=2)+"\n", encoding="utf-8")
    output = directory / "native"
    proc = subprocess.run([str(exe), str(case), "--out", str(output)],
                          capture_output=True, timeout=60, check=False)
    (directory / "stdout.log").write_bytes(proc.stdout)
    (directory / "stderr.log").write_bytes(proc.stderr)
    # Two fixed beats intentionally do not meet a 1e-12 cycle criterion.
    assert proc.returncode == 2, (proc.returncode, proc.stderr)
    summary = json.loads((output / "case.json").read_text(encoding="utf-8"))
    assert summary["cycles"] == 2 and summary["converged"] is False
    assert abs(summary["dt_s"] - T/steps) < 1e-15
    with (output / "case.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == steps
    pc_err = pin_err = discrete_err = flow_err = volume_err = 0.0
    for i, row in enumerate(rows, 1):
        # The native CLI exports the last beat; restore absolute time.
        assert abs(float(row["phase_s"]) - i*T/steps) < 1e-12
        exact, discrete = oracle(tau, steps, steps+i)
        pc, pin = float(row["P_wk"]), float(row["P_inlet"])
        qi, qo = float(row["Q_wk.in"]), float(row["Q_wk.out"])
        volume = float(row["V_wk"])
        assert all(math.isfinite(x) for x in (pc, pin, qi, qo, volume))
        pc_err = max(pc_err, abs(pc-exact))
        pin_err = max(pin_err, abs(pin-(exact+RP*Q)))
        discrete_err = max(discrete_err, abs(pc-discrete), abs(pin-(discrete+RP*Q)))
        flow_err = max(flow_err, abs(qi-Q), abs(qo-pc/RD))
        volume_err = max(volume_err, abs(volume-(tau/RD)*pc))
    assert discrete_err < 2e-7, (tau, steps, discrete_err)
    assert flow_err < 2e-8 and volume_err < 2e-7, (flow_err, volume_err)
    assert 0 <= summary["volume_max_drift_ml"] < 2e-7
    p_inf = Q*(RP+RD)
    last = float(rows[-1]["P_inlet"])
    # Finite time is not the periodic limit: native step-end asymptotic
    # error must match the exact discrete reference, not zero.
    relative = abs(last-p_inf)/p_inf
    _, expected = oracle(tau, steps, 2*steps)
    assert abs(relative - abs(expected+RP*Q-p_inf)/p_inf) < 2e-8
    result = {"tau_over_T": tau/T, "steps": steps,
              "max_continuum_pc_error_mmHg": pc_err,
              "max_continuum_pin_error_mmHg": pin_err,
              "max_discrete_error_mmHg": discrete_err,
              "max_flow_error_ml_s": flow_err, "max_volume_error_ml": volume_err,
              "asymptotic_endpoint_relative_error": relative,
              "volume_drift_ml": summary["volume_max_drift_ml"]}
    print(json.dumps(result, allow_nan=False))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe", type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    exe = args.exe.resolve(strict=True)
    args.out.mkdir(parents=True, exist_ok=False)
    results = []
    for tau in TAUS:
        group = [verify_run(exe, args.out, tau, steps) for steps in GRIDS]
        errors = [r["max_continuum_pin_error_mmHg"] for r in group]
        orders = [math.log(a/b, 2) for a, b in zip(errors, errors[1:])]
        assert all(.90 < order < 1.10 for order in orders), (tau, orders)
        results.extend(group)
        print(f"tau/T={tau/T:g}: continuum BE refinement orders {orders}")
    (args.out / "metrics.json").write_text(json.dumps({
        "schema_version": 1,
        "source": "https://doi.org/10.1007/s10439-021-02796-x",
        "scope": "equation-level RCR constant-flow response, controlled synthetic parameters",
        "results": results}, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print("Pfaller 2021 Eq 15 pure RCR analytic/discrete comparison: PASS")


if __name__ == "__main__":
    main()
