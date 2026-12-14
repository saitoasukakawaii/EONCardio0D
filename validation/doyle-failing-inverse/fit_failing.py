"""Doyle Table 2 failing Fontan: pressure-only calibration and Pp discrepancy.

Source-unit discrete reference, with independent augmented mean-pressure
integration. No native kernel in the reference, no requalification of
the historical paper miss, no inferred measurement noise.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "validation/doyle-literature-inverse"))
from fit_table2 import (SOURCE, HISTORY, DOI, PDF_SHA, parameters, constitutive,
                        edges, flow, TARGETS, write_json, digest, source_history)
sys.path.insert(0, str(ROOT / "experimental/phase-inverse-cli"))
from review_profile import model_at, same_model

STEPS = 500
STRIDE = 10
BOUND = 0.1
GRAD_TOL = 2e-6
PAPER = TARGETS["failing"]
TRAIN = np.array([PAPER["PAs"], PAPER["PAd"]])
NAMES = ("Rc", "Cls", "Cp", "Rv_plus_Rpa")
METRICS = ("PAs", "PAd", "LVEDV_ml", "SVl_ml", "Pp", "Pv", "Ppa")
CASES = (("trapezoidal", "eonopt_trust"),
         ("backward_euler", "eonopt_matrix_free_trust"))


def native_job(scheme, backend):
    p = parameters("failing")
    ra, rc, rv, rpa, rpv = p["R"]
    nodes = ["LV", "a", "v", "p"]
    specs = [("Qa", 0, 1, ra, True), ("Qc", 1, 2, rc, False),
             ("Qvpa", 2, 3, rv+rpa, False), ("Qpv", 3, 0, rpv, True)]
    branches = [dict(name=name, **{"from": nodes[i], "to": nodes[j]},
                     resistance=float(.06*r), forward_only=valve)
                for name, i, j, r, valve in specs]
    phases = []
    for systole, frac, opened in ((False, .7, ["Qc", "Qvpa", "Qpv"]),
                                   (True, .3, ["Qa", "Qc", "Qvpa"])):
        c, b = constitutive(p, systole)
        phases.append(dict(name="systole" if systole else "diastole",
                           duration_s=float(frac*p["T"]*60), steps=STEPS,
                           storage=[dict(node=name, compliance=float(cc*1000),
                                         reference_volume=float(bb*1000))
                                    for name, cc, bb in zip(nodes, c, b)],
                           open_branches=opened))
    variables = [
        dict(kind=kind, name=name, phase=phase, scale=1., lower=-BOUND,
             upper=BOUND, initial=0., prior=0., penalty=0.)
        for kind, name, phase in (("resistance", "Qc", "*"),
                                  ("compliance", "LV", "systole"))]
    observations = [
        dict(id="PAs", phase="systole", step=0, kind="pressure", name="LV",
             target=PAPER["PAs"], weight=1., role="training"),
        dict(id="PAd", phase="diastole", step=STEPS, kind="pressure", name="a",
             target=PAPER["PAd"], weight=1., role="training"),
        dict(id="LVEDV", phase="diastole", step=STEPS, kind="volume", name="LV",
             target=PAPER["LVEDV"]*1000, weight=0., role="holdout"),
        dict(id="SVl", phase="systole", step=STEPS, kind="transport", name="Qa",
             target=PAPER["SVl"]*1000, weight=0., role="holdout")]
    # Diagnostic raw pressure samples, NOT pointwise published observations.
    # Zero placeholder targets are required by the CLI schema, never fitted.
    for phase in ("diastole", "systole"):
        for k in range(0, STEPS+1, STRIDE):
            for node in ("p", "v"):
                observations.append(dict(id=f"diag_{phase}_{k}_{node}", phase=phase,
                                         step=k, kind="pressure", name=node, target=0.,
                                         weight=0., role="holdout"))
    assert len(observations) == 208
    return dict(schema_version=1, inventory_ml=5000., scheme=scheme, nodes=nodes,
                branches=branches, phases=phases, variables=variables, observations=observations,
                backend=backend, options=dict(gradient_tolerance=GRAD_TOL, max_iterations=100,
                                              max_evaluations=128, max_actions=512,
                                              cg_relative_tolerance=1e-10))


def independent(z, scheme, orbit=False, split=None):
    """7x7 independent affine theta map with two accumulated pressure integrals.

    z = [log Rc, log Cls, log Cp, log (Rv+Rpa)] relative to source.
    The last two are fixed at zero in native calibration. Vectors are in
    source units L, min, mmHg. Complex-step sees the full periodic solve
    and accumulated mean-pressure maps, not a frozen initial state.
    """
    z = np.asarray(z)
    assert z.shape == (4,)
    dtype = np.result_type(z, np.float64)
    p = parameters("failing")
    p["R"] = p["R"].astype(dtype)
    p["C"] = p["C"].astype(dtype)
    p["Cs"] = p["Cs"].astype(dtype)
    p["R"][1] *= np.exp(z[0])
    p["Cs"][0] *= np.exp(z[1])
    p["C"][2] *= np.exp(z[2])
    if split is None:
        split = 1.4/2.9
    total = (p["R"][2]+p["R"][3])*np.exp(z[3])
    p["R"][2] = split*total
    p["R"][3] = total-p["R"][2]
    theta = .5 if scheme == "trapezoidal" else 1.
    phases = []
    for systole, frac in ((False, .7), (True, .3)):
        c, b = constitutive(p, systole)
        L = np.zeros((4, 4), dtype=dtype)
        for i, j, r in edges(p, systole):
            g = 1/r
            L[i, i] -= g
            L[j, j] -= g
            L[i, j] += g
            L[j, i] += g
        A = np.zeros((7, 7), dtype=dtype)
        A[:4, :4] = L/c
        A[:4, 4] = -A[:4, :4] @ b
        # Integrate pulmonary and systemic venous storage pressures with
        # the same theta rule; the integral states do not affect volumes.
        for k, j in ((5, 3), (6, 2)):
            A[k, j] = 1/c[j]
            A[k, 4] = -b[j]/c[j]
        I = np.eye(7)
        h = frac*p["T"]/STEPS
        S = np.linalg.solve(I-theta*h*A, I+(1-theta)*h*A)
        phases.append((systole, c, b, S, np.linalg.matrix_power(S, STEPS), frac))
    Ed, Es = phases[0][4], phases[1][4]
    E = Es @ Ed
    K = np.eye(4)-E[:4, :4]
    f = E[:4, 4].copy()
    K[-1, :] = 1.
    f[-1] = 5.
    start = np.linalg.solve(K, f)
    u = np.r_[start, 1., 0., 0.]
    ed = Ed @ u
    end = Es @ ed
    assert np.max(np.abs(end[:4]-start)) < 2e-9
    pd = (ed[:4]-phases[0][2])/phases[0][1]
    ps = (ed[:4]-phases[1][2])/phases[1][1]
    pp, pv = end[5:7]/p["T"]
    # Intermediate pulmonary-arterial pressure: Pv-Rv*Qvpa.
    ppa = (1-split)*pv+split*pp
    values = np.array([ps[0], pd[1], 1000*ed[0],
                       1000*(ed[0]-start[0]), pp, pv, ppa])
    if not orbit:
        return values
    assert not np.iscomplexobj(z)
    extrema, samples = [], []
    min_volume, min_flow, inventory = float("inf"), float("inf"), 0.
    for s, c, b, S, _, frac in phases:
        rows = []
        for k in range(STEPS+1):
            v = u[:4]
            pressure = (v-b)/c
            _, obs = flow(p, s, v)
            min_volume = min(min_volume, float(np.min(v)))
            min_flow = min(min_flow, float(np.min(obs[3:])))
            inventory = max(inventory, float(abs(v.sum()-5.)))
            extrema.append(float(obs[0]))
            if k % STRIDE == 0:
                rows.append([pressure[3], pressure[2]])
            if k < STEPS:
                u = S @ u
        samples.append(np.asarray(rows))
    assert min_volume >= 0 and min_flow >= -1e-8 and inventory < 2e-9
    assert np.max(np.abs(u[:4]-start)) < 2e-9
    np.testing.assert_allclose([max(extrema), min(extrema)], values[:2], atol=2e-7, rtol=0)
    np.testing.assert_allclose(u[5:7]/p["T"], values[4:6], atol=2e-8, rtol=0)
    return values, samples, dict(min_volume_L=min_volume, min_flow_L_min=min_flow,
                                 inventory_error_L=inventory,
                                 closure_error_L=float(np.max(np.abs(u[:4]-start))))


def jacobian(z, scheme):
    z = np.asarray(z, dtype=complex)
    return np.column_stack([independent(z+1e-24j*np.eye(4)[j], scheme).imag/1e-24
                            for j in range(4)])


def reference_fit(scheme, extra=(0., 0.)):
    result = least_squares(lambda q: independent(np.r_[q, extra], scheme)[:2]-TRAIN,
                           np.zeros(2), jac=lambda q: jacobian(np.r_[q, extra], scheme)[:2, :2],
                           bounds=(-BOUND, BOUND), xtol=1e-13, gtol=1e-12, ftol=1e-13)
    assert result.success and np.max(np.abs(result.fun)) < 1e-7
    assert np.all(np.abs(result.x) < BOUND)
    z = np.r_[result.x, extra]
    assert np.linalg.svd(jacobian(z, scheme)[:2, :2], compute_uv=False)[-1] > 1.
    return z


def sparse_means(samples, scheme):
    theta = .5 if scheme == "trapezoidal" else 1.
    return sum(frac*np.mean((1-theta)*rows[:-1]+theta*rows[1:], axis=0)
               for frac, rows in zip((.7, .3), samples))


def diagnosis(z, scheme):
    J = jacobian(z, scheme)
    singular = np.linalg.svd(J[:2], compute_uv=False)
    assert singular[-1] > 1.
    # Two pressure observations for four candidate coordinates -> rank at
    # most two; here exactly two. Local compensation of Rc/Cls, not a
    # four-parameter fit or claim of uniqueness.
    dq = -np.linalg.solve(J[:2, :2], J[:2, 2:])
    conditional = J[4, 2:]+J[4, :2] @ dq
    assert np.max(np.abs(J[:2, :2] @ dq+J[:2, 2:])) < 1e-10
    scan = []
    for j in range(2):
        for sign in (-1, 1):
            extra = np.zeros(2)
            extra[j] = sign*.05
            fitted = reference_fit(scheme, extra)
            value, _, _ = independent(fitted, scheme, orbit=True)
            scan.append(dict(coordinate=NAMES[j+2], fixed_log_shift=float(extra[j]),
                             fitted_Rc_Cls=fitted[:2].tolist(),
                             pressure_target_max_error_mmHg=float(np.max(np.abs(value[:2]-TRAIN))),
                             Pp_mmHg=float(value[4]), Ppa_mmHg=float(value[6])))
    # Finite centered scan is a directional check, not a global bound.
    for j in range(2):
        central = (scan[2*j+1]["Pp_mmHg"]-scan[2*j]["Pp_mmHg"])/.1
        np.testing.assert_allclose(central, conditional[j], rtol=.01, atol=.005)
    # Exact Rv/Rpa sum invariance for the reduced volume/pressure orbit.
    # Ppa is reconstructed between the resistors and DOES depend on split.
    a = independent(z, scheme, split=.25)
    b = independent(z, scheme, split=.75)
    np.testing.assert_allclose(a[:6], b[:6], rtol=2e-9, atol=2e-8)
    np.testing.assert_allclose(b[6]-a[6], .5*(a[4]-a[5]), atol=2e-8, rtol=2e-9)
    return dict(candidate_coordinate_names=list(NAMES), pressure_jacobian_rank=2,
                pressure_jacobian_nullity=2, pressure_jacobian=J[:2].tolist(),
                pressure_singular_values=singular.tolist(),
                local_Rc_Cls_compensation=dq.tolist(),
                conditional_Pp_derivatives_mmHg_per_log_coordinate=conditional.tolist(),
                finite_conditional_scan=scan,
                split_invariance=dict(Rv_fraction=[.25, .75],
                                      max_storage_metric_difference=float(np.max(np.abs(a[:6]-b[:6]))),
                                      intermediate_Ppa_mmHg=[float(a[6]), float(b[6])]),
                scope="local four-coordinate design and four finite reference-only points; no optimizer run in native for scan")


def run_case(exe, out, scheme, backend, history):
    out.mkdir()
    job = native_job(scheme, backend)
    reference = reference_fit(scheme)
    nominal, _, _ = independent(np.zeros(4), scheme, orbit=True)
    old = history["paper"]["failing"]["computed"]
    archive = np.array([old["PAs"], old["PAd"], 1000*old["LVEDV"],
                        1000*old["SVl"], old["Pp"], old["Ppa"]])
    np.testing.assert_allclose(nominal[[0,1,2,3,4,6]], archive, atol=.05, rtol=0)
    job_path = out/"job.json"
    write_json(job_path, job)
    result = subprocess.run([str(exe), str(job_path)], capture_output=True, timeout=180)
    (out/"native-result.json").write_bytes(result.stdout)
    (out/"native-stderr.txt").write_bytes(result.stderr)
    assert result.returncode == 0, (result.returncode, result.stderr)
    fit = json.loads(result.stdout)
    assert fit["schema_version"] == 1 and fit["backend"] == backend
    assert fit["status"] == "converged" and fit["converged"] and fit["stationary"]
    assert fit["regularization_loss"] == 0 and fit["gradient_tolerance"] == GRAD_TOL
    assert 1 < fit["evaluations"] <= job["options"]["max_evaluations"]
    assert fit["projected_gradient_inf"] <= GRAD_TOL
    q = np.array(fit["coordinates"])
    assert q.shape == (2,) and np.all(np.abs(q) < BOUND)
    z = np.r_[q, 0., 0.]
    np.testing.assert_allclose(z, reference, atol=2e-6, rtol=0)
    values, samples, physical = independent(z, scheme, orbit=True)
    residual = values[:2]-TRAIN
    gradient = jacobian(z, scheme)[:2, :2].T @ residual
    loss = .5*float(residual @ residual)
    assert loss < 1e-9
    np.testing.assert_allclose(fit["data_loss"], loss, atol=1e-9, rtol=1e-5)
    np.testing.assert_allclose(fit["gradient"], gradient, atol=5e-6, rtol=1e-5)
    pg = float(np.max(np.abs(q-np.clip(q-gradient, -BOUND, BOUND))))
    assert pg <= GRAD_TOL+5e-6
    np.testing.assert_allclose(fit["projected_gradient_inf"], pg, atol=5e-6, rtol=1e-5)
    same_model(model_at(job, q.tolist()), fit["fitted_model"])
    observed = fit["observations"]
    assert len(observed) == len(job["observations"])
    expected = np.r_[values[:4], np.concatenate([s.ravel() for s in samples])]
    for row, actual, y in zip(job["observations"], observed, expected):
        for key in ("id", "role", "weight", "target"):
            assert row[key] == actual[key]
        np.testing.assert_allclose(actual["predicted"], y, rtol=2e-7, atol=2e-5)
        np.testing.assert_allclose(actual["residual"], y-row["target"], rtol=2e-7, atol=2e-5)
    nsamples = (STEPS//STRIDE)+1
    native_samples = np.array([r["predicted"] for r in observed[4:]]).reshape(2, nsamples, 2)
    mean_native = sparse_means(native_samples, scheme)
    mean_sparse_ref = sparse_means(samples, scheme)
    np.testing.assert_allclose(mean_native, mean_sparse_ref, rtol=2e-7, atol=2e-5)
    # Separate observation-grid quadrature error from native/reference error.
    np.testing.assert_allclose(mean_sparse_ref, values[4:6], rtol=0, atol=.01)
    split = 1.4/2.9
    ppa_native = float((1-split)*mean_native[1]+split*mean_native[0])
    pp_native = float(mean_native[0])
    native_metrics = dict(PAs=observed[0]["predicted"], PAd=observed[1]["predicted"],
                          LVEDV=observed[2]["predicted"]/1000, SVl=observed[3]["predicted"]/1000,
                          Pp=pp_native, Ppa=ppa_native)
    period = sum(p["duration_s"] for p in job["phases"])
    native_metrics["COl"] = 60*native_metrics["SVl"]/period
    native_metrics["PAmean"] = .3*native_metrics["PAs"]+.7*native_metrics["PAd"]
    held = {k: dict(paper=PAPER[k], fitted=v, relative_error=abs(v-PAPER[k])/abs(PAPER[k]))
            for k,v in native_metrics.items() if k not in ("PAs","PAd")}
    # Historical failing Pp remains a reported discrepancy, never a tuned
    # pressure target, even when the new local calibration is numerical PASS.
    opt = fit["optimizer"]
    assert opt["stop"] == "stationary" and 0 < opt["curvature_actions"] <= job["options"]["max_actions"]
    if backend == "eonopt_trust":
        assert opt["training_data_rank"]["rank"] == 2
    else:
        assert opt["training_data_rank"] is None
        assert opt["primal_trajectories"] == fit["evaluations"]
        assert opt["directional_actions"] == opt["curvature_actions"]
        assert opt["transpose_actions"] == fit["evaluations"]+opt["curvature_actions"]
        assert opt["reporting_primal_trajectories"] == 1
    receipt = dict(schema_version=1, doi=DOI, source_pdf_sha256=PDF_SHA,
                   scope="failing_fontan_two_pressure_calibration_and_unfitted_Pp_diagnosis",
                   scheme=scheme, backend=backend, steps_per_phase=STEPS, pressure_sample_stride=STRIDE,
                   training_ids=["PAs","PAd"], holdout_ids=["LVEDV","SVl"],
                   pressure_samples_role="zero_weight_diagnostics_not_published_pointwise_targets",
                   derived_not_independent=["COl","PAmean","Ppa"],
                   numerical_passed=True, paper_reproduction_requalified=False,
                   historical_paper_count=27, historical_paper_pass_5pct=26,
                   historical_Pp_mmHg=old["Pp"], paper_Pp_mmHg=PAPER["Pp"],
                   historical_Pp_miss_preserved=True,
                   source_equations_sha256=digest(SOURCE), historical_receipt_sha256=digest(HISTORY),
                   job_sha256=digest(job_path), native_result_sha256=digest(out/"native-result.json"),
                   native_stderr_sha256=digest(out/"native-stderr.txt"), native_executable_sha256=digest(exe),
                   native_exit_code=result.returncode, native_evaluations=fit["evaluations"],
                   native_data_loss=fit["data_loss"], fitted_coordinates=q.tolist(),
                   reference_coordinates=reference[:2].tolist(),
                   coordinate_max_error=float(np.max(np.abs(z-reference))),
                   fitted_parameter_multipliers=np.exp(q).tolist(),
                   nominal_reference=dict(zip(METRICS,nominal.tolist())),
                   fitted_reference=dict(zip(METRICS,values.tolist())),
                   native_sparse_Pp_Pv_mmHg=mean_native.tolist(),
                   independent_sparse_Pp_Pv_mmHg=mean_sparse_ref.tolist(),
                   sparse_minus_full_mean_mmHg=(mean_sparse_ref-values[4:6]).tolist(),
                   physical_reference=physical, reported_holdouts=held,
                   Pp_within_5pct_after_calibration=bool(held["Pp"]["relative_error"]<=.05),
                   diagnosis=diagnosis(reference,scheme),
                   limitations=["rounded model summaries, two fitted parameters, no noise estimate",
                                "native mean uses sparse theta quadrature; full-grid independent mean separate",
                                "finite conditional scan is reference-only, not a global feasible-region bound",
                                "no clinical validation or correction of published data"])
    write_json(out/"receipt.json",receipt)
    print(json.dumps(receipt,sort_keys=True,allow_nan=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    history = source_history()
    assert history["paper"]["failing"]["paper"] == PAPER
    args.out.mkdir(parents=True, exist_ok=False)
    for scheme,backend in CASES:
        run_case(exe,args.out/scheme,scheme,backend,history)


if __name__ == "__main__":
    main()
