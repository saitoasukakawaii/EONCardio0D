"""Targeted noisy/missing-observation native inverse validation.

References use the accepted independent scalar discrete map and complex-step
Jacobian, never the production trajectory or optimizer.
"""
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experimental/phase-inverse-cli"))
from analyze_sensitivity import analyze
from test_backends import capabilities, verify_matrix_free_counts
from test_cli import invoke
from test_inverse_dynamic import (manufactured, independent_objective, all_predictions,
                                  verify_model, START, TRUTH)
from test_sensitivity_dynamic import invoke as sensitivity_invoke
from prepare_scenario import prepare, encode

SIGMA = 0.01
MISSING = ["row_4", "row_17"]
ERRORS = [-0.8, 0.5, -1.1, 0.2, 1.0, -0.3, 0.7, -0.4, 0.6, -0.9, 0.1]


def scenario(scheme, backend):
    source = manufactured(scheme, backend)
    active = [row["id"] for row in source["observations"]
              if row["role"] == "training" and row["weight"] > 0 and row["id"] not in MISSING]
    assert len(active) == len(ERRORS) == 11
    recipe = dict(schema_version=1, sigma_scale=SIGMA, missing_training_ids=MISSING,
                  standardized_errors=dict(zip(active, ERRORS)))
    raw, receipt = prepare(encode(source), encode(recipe))
    job = json.loads(raw)
    meta = json.loads(receipt)
    assert meta["training_count"] == 14 and meta["positive_training_count"] == 11
    assert meta["holdout_count"] == 9 and meta["prepared_observation_count"] == 23
    return source, job, meta


def independent_minimum(job):
    z = START.copy()
    for _ in range(100):
        loss, g, j = independent_objective(job, z)
        if np.max(np.abs(g)) <= 2e-9:
            return z, loss
        direction = np.linalg.solve(j.T @ j, -g)
        for p in range(24):
            trial = z + direction * 0.5**p
            if np.all(np.abs(trial) < 0.5) and independent_objective(job, trial)[0] < loss:
                z = trial
                break
        else:
            raise AssertionError("independent noisy reference failed to descend")
    raise AssertionError("independent noisy reference did not reach stationarity")


def noisy_fit(exe, scheme, backend):
    source, job, meta = scenario(scheme, backend)
    reference, reference_loss = independent_minimum(job)
    assert np.max(np.abs(reference-TRUTH)) < 0.02
    assert 1e-4 < reference_loss < 1e-3
    assert all(row == original for row, original in zip(
        [r for r in job["observations"] if r["role"] == "holdout"],
        [r for r in source["observations"] if r["role"] == "holdout"]))
    fit = invoke(exe, json.dumps(job, allow_nan=False), 0)
    assert fit["backend"] == backend and fit["converged"] and fit["stationary"]
    assert fit["regularization_loss"] == 0
    z = np.asarray(fit["coordinates"])
    np.testing.assert_allclose(z, reference, rtol=0, atol=6e-6)
    loss, g, j = independent_objective(job, z)
    assert np.linalg.svd(j, compute_uv=False)[-1] > 0.5
    np.testing.assert_allclose(fit["data_loss"], loss, rtol=2e-7, atol=1e-12)
    np.testing.assert_allclose(loss, reference_loss, rtol=2e-7, atol=1e-12)
    np.testing.assert_allclose(fit["gradient"], g, rtol=1e-5, atol=5e-9)
    lower = np.array([v["lower"] for v in job["variables"]])
    upper = np.array([v["upper"] for v in job["variables"]])
    pg = float(np.max(np.abs(z-np.clip(z-g, lower, upper))))
    np.testing.assert_allclose(fit["projected_gradient_inf"], pg, rtol=1e-5, atol=5e-9)
    assert pg <= job["options"]["gradient_tolerance"] + 5e-9
    pred = all_predictions(job, z).real
    assert len(fit["observations"]) == len(job["observations"])
    assert not set(MISSING) & {r["id"] for r in fit["observations"]}
    for row, observed, y in zip(job["observations"], fit["observations"], pred):
        for k in ("id", "role", "weight", "target"):
            assert observed[k] == row[k]
        np.testing.assert_allclose(observed["predicted"], y, rtol=2e-7, atol=2e-8)
        np.testing.assert_allclose(observed["residual"], y-row["target"], rtol=2e-7, atol=2e-8)
    verify_model(job, z, fit["fitted_model"])
    assert 1 < fit["evaluations"] <= job["options"]["max_evaluations"]
    if backend == "eonopt_trust":
        assert fit["optimizer"]["training_data_rank"]["rank"] == 3
    elif backend == "eonopt_matrix_free_trust":
        verify_matrix_free_counts(fit)
    else:
        history = fit["objective_history"]
        assert len(history) == fit["iterations"] + 1
        assert all(b < a for a, b in zip(history, history[1:]))
    print(f"{scheme} {backend}: 14 training / 11 positive / 9 holdout, "
          f"rank=3, loss={loss:.9g}, independent_coordinate_error={np.max(np.abs(z-reference)):.9g}, "
          f"truth_deviation={np.max(np.abs(z-TRUTH)):.9g}, evaluations={fit['evaluations']}, "
          f"prepared_job_sha256={meta['prepared_job_sha256']}")


def rank_loss(exe):
    source = manufactured("trapezoidal", "native_adjoint")
    missing = [r["id"] for r in source["observations"]
               if r["role"] == "training" and r["weight"] > 0 and r["id"] != "row_4"]
    recipe = dict(schema_version=1, sigma_scale=SIGMA, missing_training_ids=missing,
                  standardized_errors={})
    raw, receipt = prepare(encode(source), encode(recipe))
    job = json.loads(raw)
    assert json.loads(receipt)["positive_training_count"] == 1
    z = np.array([v["initial"] for v in job["variables"]])
    _, _, expected_j = independent_objective(job, z)
    native = sensitivity_invoke(exe, job)
    np.testing.assert_allclose(native["weighted_jacobian"], expected_j, rtol=2e-7, atol=2e-8)
    result = analyze(native, SIGMA)
    assert result["rank"] == 1 and result["nullity"] == 2
    assert result["covariance_z"] is None and result["intervals_z"] is None
    assert "rank deficient" in result["covariance_unavailable_reason"]
    print("missing-observation rank loss: rank=1, nullity=2, covariance withheld; no optimizer executed")


def main():
    exe = str(Path(sys.argv[1]).resolve(strict=True))
    cap = capabilities(exe)["backends"]
    cases = [("backward_euler", "native_adjoint"), ("backward_euler", "eonopt_trust"),
             ("trapezoidal", "eonopt_matrix_free_trust")]
    assert all(cap[b] for _, b in cases)
    for scheme, backend in cases:
        noisy_fit(exe, scheme, backend)
    rank_loss(exe)


if __name__ == "__main__":
    main()
