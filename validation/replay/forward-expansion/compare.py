"""Compare EON samples to original pinned Bjordalsbakke Python models and literal Eqs. 11 and 15."""
import csv
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

import numpy as np
from scipy.integrate import solve_ivp


def load(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected source revision: {path}")
    spec = spec_from_file_location(path.stem, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference(name):
    closed = name in ("closed", "closed_control", "eq11")
    module = models["closed" if closed else "open"]
    model = module.VaryingElastance()
    if name in ("control", "eq15", "closed_control", "eq11"):
        model.set_pars(E_min=.055, R_mv=.02)
    if name not in ("eq11", "eq15"):
        series, t, sol = module.solve_to_steady_state(model)
    else:
        # Keep the Qsys expression in Eqs. 11/15 exactly as printed in 2023.
        # Here C_ao and R_sys are the original, physical parameters.
        def rhs(t, u):
            v, psa = u[:2]
            psv = u[2] if closed else 6.
            e = model.elastance(t % model.T)
            plv = (.055 + (model.E_max-.055)*e)*v - 4.
            qmv = max(psv-plv, 0.)/.02
            qav = max(plv-psa, 0.)/model.Z_ao
            qsys = (max(plv, psa)-psv)/model.R_sys
            dy = [qmv-qav, (qav-qsys)/model.C_ao]
            if closed:
                dy.append((qsys-qmv)/model.C_sv)
            return dy

        t = model.T*np.linspace(4, 5, 100)
        sol = solve_ivp(rhs, [0., 5*model.T], model.calc_consistent_initial_values(), dense_output=True,
                        method="DOP853", atol=1e-11, rtol=1e-10)
        _, series = model.calc_all(t, sol.sol(t))
        series["Q_aosv"] = (series["P_ao"]-series.get("P_sv", 6.))/model.R_sys
    if not sol.success:
        raise ValueError(sol.message)
    return np.column_stack([t, series["P_lv"], sol.sol(t)[1],
        series.get("P_sv", 6.*np.ones_like(t)), series["P_ao"], series["V_lv"],
        series["Q_lvao"], series["Q_svlv" if closed else "Q_lv_in"],
        series["Q_aosv"]])


out = Path(sys.argv[1])
ref = Path(sys.argv[2])
models = {
    "closed": load(ref/"scipy_vewk3_MVP.py",
                   "aba4781ec2591c2d517dcd140786869068dc8112d5c04510fe032a2fdddb1b0b"),
    "open": load(ref/"scipy_vewk3_openloop.py",
                 "d6bb0a1fa0aa244f88e16190f99981870cd1427b18938866e2920ec8a7a86b5b")}
with (out/"eon.csv").open() as f:
    data = list(csv.DictReader(f))
names = ["time", "plv", "psa", "psv", "pao", "vlv", "qav", "qmv", "qsys"]
# Units are seconds, mmHg, mL, mL/s. Pointwise tolerances also apply to refinement.
limits = np.array([1e-10, .005, .005, .005, .005, .005, .25, .25, .25])
passed = True
with (out/"reference.csv").open("w", newline="") as f, (out/"metrics.csv").open("w", newline="") as g:
    writer, metrics = csv.writer(f), csv.writer(g)
    writer.writerow(["case"] + names)
    metrics.writerow(["case", "source", "SBP", "DBP", "mean_sample_pressure", "SV", "CO", "peak_Qav"])
    for case in ("closed", "open", "control", "eq15", "closed_control", "eq11"):
        target = reference(case)
        for row in target:
            writer.writerow([case, *row])

        def wave(n):
            return np.array([[float(r[k]) for k in names] for r in data
                             if r["case"] == case and int(r["substeps"]) == n])

        fine, coarse = wave(128), wave(64)
        if fine.shape != (100, 9) or coarse.shape != fine.shape or target.shape != fine.shape:
            raise ValueError("Mismatched sample count")
        for label, waveforms in [("reference", target), ("EON", fine)]:
            p, sv = waveforms[:, 4], np.ptp(waveforms[:, 5])
            values = [p.max(), p.min(), p.mean(), sv, .073*sv, waveforms[:, 6].max()]
            report = [case, label] + [f"{v:.9g}" for v in values]
            metrics.writerow(report)
            print("RESULT", ",".join(report))
        for label, other in [("max_error", target), ("refinement", coarse)]:
            err = np.max(np.abs(fine-other), axis=0)
            print("ERRORS", case, label, ",".join(f"{v:.5g}" for v in err))
            passed &= np.all(err <= limits)
if not passed:
    sys.exit("Trajectory or refinement threshold exceeded")
