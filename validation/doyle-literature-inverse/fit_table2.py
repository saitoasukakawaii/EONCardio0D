"""Doyle Table 2 healthy Fontan: bounded two-coordinate literature calibration.

Targets are published rounded summaries, not source-model-generated targets
or independent patient measurements. The numerical oracle uses the original
L/min equations and independent discrete affine maps, not a native kernel.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "validation/literature-refresh/doyle2021/doyle2021.py"
HISTORY = ROOT / "docs/literature-refresh/doyle2021-receipt.json"
sys.path.insert(0, str(SOURCE.parent))
from doyle2021 import parameters, constitutive, edges, flow, TARGETS

DOI = "10.1093/imammb/dqab012"
PDF_SHA = "aa6f4018100cc1dcd58f3215de3fc4a46f0806b2e2cc0f102f097b9ed905b3df"
STEPS = 500
BOUND = 0.1
GRAD_TOL = 2e-6
METRICS = ("PAs", "PAd", "LVEDV", "SVl")
CASES = (("trapezoidal", "eonopt_trust"),
         ("backward_euler", "eonopt_matrix_free_trust"))


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write("\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_history():
    record = json.loads(HISTORY.read_text(encoding="utf-8"))
    assert record["doi"] == DOI and record["source_pdf_sha256"] == PDF_SHA
    history = record["receipt"]
    assert history["numerical_passed"] is True and history["paper_all_passed"] is False
    assert history["paper_pass_5pct"] == 26 and history["paper_count"] == 27
    assert history["paper"]["failing"]["paper_misses"] == ["Pp"]
    assert history["paper"]["healthy"]["paper"] == TARGETS["healthy"]
    return history


def native_job(scheme, backend):
    """Map the already-reviewed source parameters to native mL/s units."""
    p = parameters("healthy")
    ra, rc, rv, rpa, rpv = p["R"]
    nodes = ["LV", "a", "v", "p"]
    specs = [("Qa", 0, 1, ra, True), ("Qc", 1, 2, rc, False),
             ("Qvpa", 2, 3, rv+rpa, False), ("Qpv", 3, 0, rpv, True)]
    branches = [dict(name=name, **{"from": nodes[i], "to": nodes[j]},
                     resistance=float(0.06*r), forward_only=one_way)
                for name, i, j, r, one_way in specs]
    phases = []
    for systole, fraction, opened in ((False, .7, ["Qc", "Qvpa", "Qpv"]),
                                      (True, .3, ["Qa", "Qc", "Qvpa"])):
        c, b = constitutive(p, systole)
        phases.append(dict(name="systole" if systole else "diastole",
                           duration_s=float(fraction*p["T"]*60), steps=STEPS,
                           storage=[dict(node=name, compliance=float(cc*1000),
                                         reference_volume=float(bb*1000))
                                    for name, cc, bb in zip(nodes, c, b)],
                           open_branches=opened))
    variables = [
        dict(kind="resistance", name="Qc", phase="*", scale=1., lower=-BOUND,
             upper=BOUND, initial=0., prior=0., penalty=0.),
        dict(kind="compliance", name="LV", phase="systole", scale=1., lower=-BOUND,
             upper=BOUND, initial=0., prior=0., penalty=0.),
    ]
    paper = TARGETS["healthy"]
    # Equal numerical pressure residual weights, not a measured noise model.
    observations = [
        dict(id="PAs", phase="systole", step=0, kind="pressure", name="LV",
             target=paper["PAs"], weight=1., role="training"),
        dict(id="PAd", phase="diastole", step=STEPS, kind="pressure", name="a",
             target=paper["PAd"], weight=1., role="training"),
        dict(id="LVEDV", phase="diastole", step=STEPS, kind="volume", name="LV",
             target=paper["LVEDV"]*1000, weight=0., role="holdout"),
        dict(id="SVl", phase="systole", step=STEPS, kind="transport", name="Qa",
             target=paper["SVl"]*1000, weight=0., role="holdout"),
    ]
    return dict(schema_version=1, inventory_ml=5000., scheme=scheme, nodes=nodes,
                branches=branches, phases=phases, variables=variables, observations=observations,
                backend=backend, options=dict(gradient_tolerance=GRAD_TOL, max_iterations=100,
                                              max_evaluations=128, max_actions=512,
                                              cg_relative_tolerance=1e-10))


def independent(z, scheme, check_orbit=False):
    """Independent source-unit theta step, periodic closure and phase limits."""
    p = parameters("healthy")
    dtype = np.result_type(z, np.float64)
    p["R"] = p["R"].astype(dtype)
    p["Cs"] = p["Cs"].astype(dtype)
    p["R"][1] *= np.exp(z[0])
    p["Cs"][0] *= np.exp(z[1])
    theta = .5 if scheme == "trapezoidal" else 1.
    phases = []
    for s, fraction in ((False, .7), (True, .3)):
        c, b = constitutive(p, s)
        n = len(c)
        L = np.zeros((n, n), dtype=dtype)
        for i, j, r in edges(p, s):
            g = 1/r
            L[i, i] -= g
            L[j, j] -= g
            L[i, j] += g
            L[j, i] += g
        M = L / c
        A = np.zeros((n+1, n+1), dtype=dtype)
        A[:n, :n] = M
        A[:n, n] = -M @ b
        I = np.eye(n+1)
        h = fraction*p["T"]/STEPS
        S = np.linalg.solve(I-theta*h*A, I+(1-theta)*h*A)
        phases.append((s, c, b, S, np.linalg.matrix_power(S, STEPS)))
    Ed, Es = phases[0][4], phases[1][4]
    E = Es @ Ed
    K = np.eye(n)-E[:n, :n]
    f = E[:n, n].copy()
    K[-1, :] = 1.
    f[-1] = 5.
    start = np.linalg.solve(K, f)
    ed = (Ed @ np.r_[start, 1.])[:-1]
    end = (E @ np.r_[start, 1.])[:-1]
    assert np.max(np.abs(end-start)) < 2e-9
    pd = (ed-phases[0][2])/phases[0][1]
    ps = (ed-phases[1][2])/phases[1][1]
    # Only Qa is open from the LV in systole; whole-cycle signed Qa
    # transport is therefore exactly the stroke volume by conservation.
    values = np.array([ps[0], pd[1], 1000*ed[0], 1000*(ed[0]-start[0])])
    if check_orbit:
        assert not np.iscomplexobj(z)
        # Confirm extrema semantics, physical volumes and forward flow on
        # the accepted grid rather than assuming printed phase labels.
        u = np.r_[start, 1.]
        pa = []
        for s, _, _, S, _ in phases:
            for k in range(STEPS+1):
                v = u[:-1]
                _, obs = flow(p, s, v)
                assert np.min(v) >= 0 and abs(v.sum()-5.) < 2e-9
                assert np.min(obs[3:]) >= -1e-8
                pa.append(float(obs[0]))
                if k < STEPS:
                    u = S @ u
        assert np.max(np.abs(u[:-1]-start)) < 2e-9
        np.testing.assert_allclose([max(pa), min(pa)], values[:2], atol=2e-7, rtol=0)
    return values


def jacobian(z, scheme):
    result = []
    for j in range(2):
        q = np.asarray(z, dtype=complex).copy()
        q[j] += 1j*1e-24
        result.append(independent(q, scheme).imag/1e-24)
    return np.column_stack(result)


def reference_fit(scheme):
    paper = TARGETS["healthy"]
    y = np.array([paper["PAs"], paper["PAd"]])
    result = least_squares(lambda z: independent(z, scheme)[:2]-y, np.zeros(2),
                           jac=lambda z: jacobian(z, scheme)[:2],
                           bounds=(-BOUND, BOUND), xtol=1e-13, gtol=1e-12, ftol=1e-13)
    assert result.success and np.linalg.norm(result.fun, ord=np.inf) < 1e-7
    assert np.all(np.abs(result.x) < BOUND)
    assert np.linalg.svd(jacobian(result.x, scheme)[:2], compute_uv=False)[-1] > 1.
    independent(result.x, scheme, check_orbit=True)
    return result.x


def verify_fit(job, fit, scheme, backend, reference):
    assert fit["schema_version"] == 1 and fit["backend"] == backend
    assert fit["status"] == "converged" and fit["converged"] and fit["stationary"]
    assert fit["regularization_loss"] == 0.
    assert fit["gradient_tolerance"] == GRAD_TOL
    assert 1 < fit["evaluations"] <= job["options"]["max_evaluations"]
    assert fit["projected_gradient_inf"] <= GRAD_TOL
    z = np.array(fit["coordinates"])
    assert z.shape == (2,) and np.all(np.abs(z) < BOUND)
    np.testing.assert_allclose(z, reference, atol=2e-6, rtol=0)
    expected = independent(z, scheme, check_orbit=True)
    targets = np.array([o["target"] for o in job["observations"]])
    residual = expected[:2]-targets[:2]
    gradient = jacobian(z, scheme)[:2].T @ residual
    loss = 0.5*float(residual @ residual)
    assert loss < 1e-9
    np.testing.assert_allclose(fit["data_loss"], loss, atol=1e-9, rtol=1e-5)
    np.testing.assert_allclose(fit["gradient"], gradient, atol=5e-6, rtol=1e-5)
    pg = float(np.max(np.abs(z-np.clip(z-gradient, -BOUND, BOUND))))
    assert pg <= GRAD_TOL+5e-6
    np.testing.assert_allclose(fit["projected_gradient_inf"], pg, atol=5e-6, rtol=1e-5)
    observed = fit["observations"]
    assert len(observed) == len(job["observations"])
    for row, actual, y in zip(job["observations"], observed, expected):
        for key in ("id", "role", "weight", "target"):
            assert row[key] == actual[key]
        np.testing.assert_allclose(actual["predicted"], y, rtol=2e-7, atol=2e-5)
        np.testing.assert_allclose(actual["residual"], y-row["target"], rtol=2e-7, atol=2e-5)
    model = fit["fitted_model"]
    assert model["nodes"] == job["nodes"] and model["inventory_ml"] == job["inventory_ml"]
    assert model["scheme"] == job["scheme"]
    assert len(model["branches"]) == len(job["branches"]) and len(model["phases"]) == 2
    for old, new in zip(job["branches"], model["branches"]):
        for k in ("name", "from", "to", "forward_only"):
            assert old[k] == new[k]
        r = old["resistance"]*(np.exp(z[0]) if old["name"] == "Qc" else 1.)
        np.testing.assert_allclose(new["resistance"], r, rtol=2e-12)
    for old, new in zip(job["phases"], model["phases"]):
        for k in ("name", "steps", "duration_s", "open_branches"):
            assert old[k] == new[k]
        for a, b in zip(old["storage"], new["storage"]):
            assert a["node"] == b["node"] and a["reference_volume"] == b["reference_volume"]
            c = a["compliance"]*(np.exp(z[1]) if old["name"] == "systole" and a["node"] == "LV" else 1.)
            np.testing.assert_allclose(b["compliance"], c, rtol=2e-12)
    opt = fit["optimizer"]
    assert opt["stop"] == "stationary" and 0 < opt["curvature_actions"] <= job["options"]["max_actions"]
    if backend == "eonopt_trust":
        assert opt["training_data_rank"]["rank"] == 2
    else:
        assert opt["training_data_rank"] is None
        assert opt["primal_trajectories"] == fit["evaluations"]
        assert opt["directional_actions"] == opt["curvature_actions"]
        assert opt["transpose_actions"] == fit["evaluations"] + opt["curvature_actions"]
        assert opt["reporting_primal_trajectories"] == 1
    return z, expected


def run_case(exe, out, scheme, backend, history):
    out.mkdir()
    job = native_job(scheme, backend)
    reference = reference_fit(scheme)
    nominal = independent(np.zeros(2), scheme, check_orbit=True)
    continuous = history["paper"]["healthy"]["computed"]
    old = np.array([continuous["PAs"], continuous["PAd"],
                    continuous["LVEDV"]*1000, continuous["SVl"]*1000])
    # Source mapping sanity against existing archived values, not a rerun
    # of the historical washout or a modification to its acceptance gate.
    assert np.max(np.abs(nominal-old)) < 0.05
    job_path = out/"job.json"
    write_json(job_path, job)
    result = subprocess.run([str(exe), str(job_path)], capture_output=True, timeout=180)
    (out/"native-result.json").write_bytes(result.stdout)
    (out/"native-stderr.txt").write_bytes(result.stderr)
    assert result.returncode == 0, (result.returncode, result.stderr)
    fit = json.loads(result.stdout)
    z, expected = verify_fit(job, fit, scheme, backend, reference)
    values = {row["id"]: row["predicted"] for row in fit["observations"]}
    values["LVEDV"] /= 1000
    values["SVl"] /= 1000
    period_s = sum(p["duration_s"] for p in job["phases"])
    values["COl"] = 60*values["SVl"]/period_s
    paper = TARGETS["healthy"]
    # These three are reported, not independent validation gates: COl and
    # SVl share the same information, and the source targets are rounded.
    held = {key: {"paper": paper[key], "fitted": values[key],
                  "relative_error": abs(values[key]-paper[key])/abs(paper[key])}
            for key in ("LVEDV", "SVl", "COl")}
    J = jacobian(z, scheme)[:2]
    receipt = dict(schema_version=1, doi=DOI, source_pdf_sha256=PDF_SHA,
                   scope="healthy_fontan_two_rounded_pressure_targets_local_calibration",
                   scheme=scheme, backend=backend, steps_per_phase=STEPS,
                   training_ids=["PAs", "PAd"], holdout_ids=["LVEDV", "SVl"],
                   derived_not_independent=["COl"], unassessed_metrics=["PAmean", "Ppa", "Pp"],
                   source_equations_sha256=digest(SOURCE), historical_receipt_sha256=digest(HISTORY),
                   job_sha256=digest(job_path), native_result_sha256=digest(out/"native-result.json"),
                   native_stderr_sha256=digest(out/"native-stderr.txt"), native_executable_sha256=digest(exe),
                   native_exit_code=result.returncode,
                   reference_coordinates=reference.tolist(), fitted_coordinates=z.tolist(),
                   coordinate_max_error=float(np.max(np.abs(z-reference))),
                   parameter_multipliers=np.exp(z).tolist(),
                   fitted_Rc_paper_units=float(parameters("healthy")["R"][1]*np.exp(z[0])),
                   fitted_Cls_L_per_mmHg=float(parameters("healthy")["Cs"][0]*np.exp(z[1])),
                   nominal_reference_native_units=dict(zip(METRICS, nominal.tolist())),
                   fitted_reference_native_units=dict(zip(METRICS, expected.tolist())),
                   singular_values=np.linalg.svd(J, compute_uv=False).tolist(),
                   native_evaluations=fit["evaluations"], native_data_loss=fit["data_loss"],
                   reported_holdouts=held, paper_reproduction_requalified=False,
                   historical_failing_Pp_miss_preserved=True,
                   limitations=["two rounded pressure summaries and two fitted coordinates",
                                "no measurement variance or covariance estimate",
                                "holdouts from same paper, not independent clinical data",
                                "local calibration, not global identifiability or clinical validation"])
    write_json(out/"receipt.json", receipt)
    print(json.dumps(receipt, sort_keys=True, allow_nan=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    history = source_history()
    args.out.mkdir(parents=True, exist_ok=False)
    for scheme, backend in CASES:
        run_case(exe, args.out/scheme, scheme, backend, history)


if __name__ == "__main__":
    main()
