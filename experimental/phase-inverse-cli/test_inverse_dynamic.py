"""Independent manufactured dynamic inverse qualification, not literature replay.

The reference model is a scalar discrete periodic map, independent of the
native forward/adjoint/optimizer implementation. Only the real CLI under
test executes production kernels.
"""
import copy
import json
from pathlib import Path
import sys

import numpy as np
from test_backends import capabilities, verify_matrix_free_counts
from test_cli import invoke
from test_sensitivity_dynamic import job_for, oracle

TRUTH = np.array([0.23, -0.15, 0.35])
START = np.array([0.10, -0.05, 0.20])
GRAD_TOL = 2e-7
COORD_TOL = 2e-6
ROW_RTOL = 2e-7
ROW_ATOL = 2e-8
MAX_NATIVE_EVAL = 2048
MAX_TRUST_EVAL = 512


def all_predictions(job, z):
    # The oracle returns training rows only. Evaluate the identical original
    # row layout, including holdouts, without feeding it to any optimizer.
    query = copy.deepcopy(job)
    for row in query["observations"]:
        row["role"] = "training"
    return oracle(query, np.asarray(z))


def manufactured(scheme, backend):
    job = job_for(scheme)
    target = all_predictions(job, TRUTH).real
    for row, y in zip(job["observations"], target):
        if row["id"] == "excluded":
            # Retain the adversarial, high-weight holdout from DYN-01.
            assert row["role"] == "holdout" and row["weight"] == 1e6
            continue
        row["target"] = float(y)
        # Use the exact same <=16-row objective on every backend.
        if int(row["id"].removeprefix("row_")) % 3 == 0:
            row["role"] = "holdout"
    for variable, initial in zip(job["variables"], START):
        variable["initial"] = float(initial)
    assert sum(row["role"] == "training" for row in job["observations"]) == 16
    job["backend"] = backend
    if backend == "native_adjoint":
        job["options"] = dict(gradient_tolerance=GRAD_TOL,
                              max_iterations=800, max_evaluations=MAX_NATIVE_EVAL)
    else:
        job["options"] = dict(gradient_tolerance=GRAD_TOL,
                              max_iterations=200, max_evaluations=MAX_TRUST_EVAL,
                              max_actions=2048, cg_relative_tolerance=1e-10)
    return job


def independent_objective(job, z):
    z = np.asarray(z, dtype=float)
    rows = [r for r in job["observations"] if r["role"] == "training"]
    weight = np.sqrt([r["weight"] for r in rows])
    target = np.array([r["target"] for r in rows])
    y = oracle(job, z)
    assert np.max(np.abs(y.imag)) == 0.0
    residual = weight * (y.real - target)
    jac = []
    h = 1e-25
    for j in range(len(z)):
        zz = z.astype(complex)
        zz[j] += 1j * h
        jac.append(weight * oracle(job, zz).imag / h)
    jac = np.column_stack(jac)
    return 0.5 * float(residual @ residual), jac.T @ residual, jac


def verify_model(job, z, model):
    # Check relative log-R/C and additive Vref coordinate transforms,
    # including the parameters that must remain unchanged.
    q = z * np.array([v["scale"] for v in job["variables"]])
    assert model["nodes"] == job["nodes"]
    assert model["inventory_ml"] == job["inventory_ml"]
    assert model["scheme"] == job["scheme"]
    assert len(model["branches"]) == 1 and len(model["phases"]) == 2
    old = job["branches"][0]
    new = model["branches"][0]
    for field in ("name", "from", "to", "forward_only"):
        assert old[field] == new[field]
    np.testing.assert_allclose(new["resistance"],
                               old["resistance"] * np.exp(q[0]), rtol=2e-12)
    for k, (old, new) in enumerate(zip(job["phases"], model["phases"])):
        for field in ("name", "duration_s", "steps", "open_branches"):
            assert old[field] == new[field]
        assert len(new["storage"]) == 2
        for j, (a, b) in enumerate(zip(old["storage"], new["storage"])):
            assert a["node"] == b["node"]
            c = a["compliance"] * (np.exp(q[1]) if (k, j) == (0, 0) else 1.0)
            v = a["reference_volume"] + (q[2] if (k, j) == (1, 1) else 0.0)
            np.testing.assert_allclose(b["compliance"], c, rtol=2e-12)
            np.testing.assert_allclose(b["reference_volume"], v, rtol=2e-12)


def verify_fit(exe, scheme, backend):
    job = manufactured(scheme, backend)
    start_loss, _, _ = independent_objective(job, START)
    truth_loss, _, truth_jac = independent_objective(job, TRUTH)
    singular = np.linalg.svd(truth_jac, compute_uv=False)
    assert singular[-1] > 0.5 and truth_loss < 1e-24 and start_loss > 0.1

    fit = invoke(exe, json.dumps(job, allow_nan=False), 0)
    assert fit["backend"] == backend
    assert fit["converged"] and fit["stationary"] and fit["status"] == "converged"
    assert fit["gradient_tolerance"] == GRAD_TOL
    z = np.asarray(fit["coordinates"])
    assert z.shape == (3,) and np.isfinite(z).all()
    np.testing.assert_allclose(z, TRUTH, atol=COORD_TOL, rtol=0)
    assert fit["regularization_loss"] == 0.0

    independent_loss, gradient, _ = independent_objective(job, z)
    lower = np.array([v["lower"] for v in job["variables"]])
    upper = np.array([v["upper"] for v in job["variables"]])
    assert np.all(z >= lower) and np.all(z <= upper)
    projected = float(np.max(np.abs(z - np.clip(z-gradient, lower, upper))))
    assert independent_loss < 1e-10
    np.testing.assert_allclose(fit["data_loss"], independent_loss, rtol=1e-5, atol=1e-12)
    np.testing.assert_allclose(fit["gradient"], gradient, rtol=5e-6, atol=5e-9)
    np.testing.assert_allclose(fit["projected_gradient_inf"], projected, rtol=5e-6, atol=5e-9)
    assert fit["projected_gradient_inf"] <= GRAD_TOL and projected <= GRAD_TOL + 5e-9

    predictions = all_predictions(job, z).real
    assert len(fit["observations"]) == len(job["observations"])
    for expected, observed, value in zip(job["observations"], fit["observations"], predictions):
        for field in ("id", "role", "weight", "target"):
            assert expected[field] == observed[field]
        np.testing.assert_allclose(observed["predicted"], value, rtol=ROW_RTOL, atol=ROW_ATOL)
        np.testing.assert_allclose(observed["residual"], value-expected["target"],
                                   rtol=ROW_RTOL, atol=ROW_ATOL)
        if expected["role"] == "holdout" and expected["id"] != "excluded":
            assert abs(observed["residual"]) < 2e-5
    verify_model(job, z, fit["fitted_model"])

    assert 1 < fit["evaluations"] <= job["options"]["max_evaluations"]
    if backend == "native_adjoint":
        history = fit["objective_history"]
        assert len(history) == fit["iterations"] + 1
        assert all(b < a for a, b in zip(history, history[1:]))
        np.testing.assert_allclose(history[0], start_loss, rtol=ROW_RTOL)
        np.testing.assert_allclose(history[-1], independent_loss, rtol=1e-5, atol=1e-12)
    else:
        optimizer = fit["optimizer"]
        assert optimizer["stop"] == "stationary"
        assert 0 < optimizer["curvature_actions"] <= job["options"]["max_actions"]
        if backend == "eonopt_trust":
            assert optimizer["training_data_rank"]["rank"] == 3
        else:
            verify_matrix_free_counts(fit)

    # Preserve the nonstationary result on a hard evaluation budget.
    limited = copy.deepcopy(job)
    limited["options"]["max_evaluations"] = 1
    stopped = invoke(exe, json.dumps(limited, allow_nan=False), 2)
    assert stopped["status"] == "evaluation_limit" and not stopped["converged"]
    assert not stopped["stationary"] and stopped["evaluations"] == 1
    assert stopped["coordinates"] == START.tolist()
    np.testing.assert_allclose(stopped["data_loss"], start_loss, rtol=ROW_RTOL)
    if backend == "eonopt_matrix_free_trust":
        verify_matrix_free_counts(stopped)
    print(f"{scheme} {backend}: 16 training rows, rank=3, "
          f"coordinate max error={np.max(np.abs(z-TRUTH)):.9g}, "
          f"loss={independent_loss:.9g}, projected gradient={projected:.9g}, "
          f"evaluations={fit['evaluations']}; budget-stop verified")


def main():
    exe = str(Path(sys.argv[1]).resolve(strict=True))
    mode = sys.argv[2]
    assert mode in ("native", "integrated")
    backends = ("native_adjoint",) if mode == "native" else (
        "eonopt_trust", "eonopt_matrix_free_trust")
    cap = capabilities(exe)["backends"]
    assert all(cap[backend] for backend in backends)
    for scheme in ("backward_euler", "trapezoidal"):
        for backend in backends:
            verify_fit(exe, scheme, backend)


if __name__ == "__main__":
    main()
