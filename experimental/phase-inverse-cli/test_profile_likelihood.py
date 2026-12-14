"""Exact fixed-coordinate profile tests, with independent analytic references."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from test_cli import analytic_job
from review_profile import review
from test_backends import capabilities
from test_inverse_dynamic import manufactured, independent_objective, verify_model, TRUTH

SIGMA = 1.7
GRID = [-0.5, 0.16, 0.5]
TRUE = np.array([0.16, -0.12])
A = np.array([[-0.24, -0.16], [0.72, -0.32]])
W = np.array([4.0, 1.0])


def invoke(exe, job, index, sigma, grid, expected=0, error=None):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "job.json"
        path.write_text(json.dumps(job, allow_nan=False), encoding="utf-8")
        cmd = [exe, "--profile", str(path), str(index), str(sigma), *map(str, grid)]
        proc = subprocess.run(cmd, capture_output=True, timeout=60)
    assert proc.returncode == expected, (proc.returncode, proc.stdout, proc.stderr)
    if expected == 1:
        assert not proc.stdout.strip() and proc.stderr
        if error:
            assert error.encode() in proc.stderr, proc.stderr
        return None
    return json.loads(proc.stdout)


def quadratic_case(backend):
    job = analytic_job()
    job["backend"] = backend
    for storage, value in zip(job["phases"][0]["storage"], (1.0, 1.5)):
        storage["reference_volume"] = value
    job["variables"] = [
        dict(kind="reference_volume", name="a", phase="*", scale=1.2,
             lower=-0.5, upper=0.5, initial=0.0, prior=0.0, penalty=0.0),
        dict(kind="reference_volume", name="b", phase="*", scale=0.8,
             lower=-0.2, upper=0.2, initial=0.0, prior=0.0, penalty=0.0),
    ]
    target = np.array([3.5, 8.0]) + A @ TRUE
    job["observations"] = [
        dict(id="pressure", phase="resting", step=0, kind="pressure", name="a",
             weight=4.0, role="training", target=float(target[0])),
        dict(id="volume", phase="resting", step=40, kind="volume", name="a",
             weight=1.0, role="training", target=float(target[1])),
        dict(id="excluded", phase="resting", step=20, kind="volume", name="b",
             weight=1e6, role="holdout", target=1e6),
    ]
    job["options"] = dict(gradient_tolerance=1e-8, max_evaluations=128,
                          max_iterations=120)
    if backend != "native_adjoint":
        job["options"]["max_actions"] = 512
    return job


def header(report, index, grid, backend):
    assert report["format"] == "eon-phase-profile-likelihood" and report["schema_version"] == 1
    assert report["scope"] == "local_stationary_grid_not_global_or_confidence_interval"
    assert report["status"] == "complete_local_grid" and report["complete"] is True
    assert report["fixed_coordinate_index"] == index and report["requested_grid"] == list(grid)
    assert report["sigma_scale"] == SIGMA
    assert report["baseline_fit"]["backend"] == backend
    assert report["baseline_fit"]["converged"] and report["baseline_fit"]["stationary"]
    assert report["baseline_fit"]["regularization_loss"] == 0
    assert report["baseline_fit"]["data_loss"] < 1e-10
    assert len(report["points"]) == len(grid)


def check_point(report, point, grid_value, expected, loss, gradient, backend):
    index = report["fixed_coordinate_index"]
    free = report["nuisance_indices"]
    z = np.array(point["full_coordinates"])
    assert z[index] == grid_value == point["fixed_coordinate"]
    np.testing.assert_allclose(z, expected, atol=3e-6, rtol=0)
    fit = point["nuisance_fit"]
    assert fit["backend"] == backend and fit["converged"] and fit["stationary"]
    assert fit["regularization_loss"] == 0 and point["status"] == "stationary_local_point"
    np.testing.assert_array_equal(fit["coordinates"], z[free])
    assert len(fit["gradient"]) == len(free)
    np.testing.assert_allclose(fit["data_loss"], loss, rtol=2e-5, atol=2e-10)
    np.testing.assert_allclose(fit["gradient"], gradient[free], rtol=2e-5, atol=2e-8)
    delta = fit["data_loss"] - report["baseline_fit"]["data_loss"]
    np.testing.assert_allclose(point["delta_data_loss"], delta, atol=1e-14)
    np.testing.assert_allclose(point["minus_two_log_likelihood_ratio"],
                               2.0 * max(delta, 0.0) / SIGMA**2, atol=1e-12)
    return z


def quadratic(exe, backend):
    job = quadratic_case(backend)
    report = invoke(exe, job, 0, SIGMA, GRID)
    header(report, 0, GRID, backend)
    assert report["nuisance_indices"] == [1]
    np.testing.assert_allclose(report["baseline_fit"]["coordinates"], TRUE, atol=3e-6)
    hess = A.T @ (W[:, None] * A)
    for grid_value, point in zip(GRID, report["points"]):
        zb = TRUE[1] - hess[1, 0] / hess[1, 1] * (grid_value - TRUE[0])
        expected = np.array([grid_value, np.clip(zb, -0.2, 0.2)])
        z = np.array(point["full_coordinates"])
        residual = A @ (z - TRUE)
        loss = 0.5 * float(residual @ (W * residual))
        gradient = hess @ (z - TRUE)
        check_point(report, point, grid_value, expected, loss, gradient, backend)
        model = point["nuisance_fit"]["fitted_model"]["phases"][0]["storage"]
        np.testing.assert_allclose([model[0]["reference_volume"], model[1]["reference_volume"]],
                                   [1.0 + 1.2*z[0], 1.5 + 0.8*z[1]], atol=2e-12)
    # Exact conditional minimum can be on a nuisance bound; fixed-coordinate
    # gradients are not incorrectly used for nuisance stationarity.
    assert abs(report["points"][0]["full_coordinates"][1] + 0.2) < 1e-10
    assert report["points"][1]["minus_two_log_likelihood_ratio"] < 1e-10
    assert report["points"][0]["minus_two_log_likelihood_ratio"] > 0
    offline = review(job, report, .10)
    run, = offline["compatible_sample_runs"]
    assert run["sample_indices"] == [1] and run["left"]["crossing_bracket"] == GRID[:2]
    assert run["right"]["crossing_bracket"] == GRID[1:]
    assert not offline["confidence_interval_certified"]
    print(f"{backend}: analytic quadratic profile, active nuisance bound, exact coordinate elimination passed")

    if backend == "native_adjoint":
        bad = copy.deepcopy(job)
        bad["variables"][0]["penalty"] = 1.0
        invoke(exe, bad, 0, SIGMA, GRID, 1, "zero parameter penalties")
        for grid in ([0.0, 0.0], [-0.51, 0.1], [0.3, 0.2]):
            invoke(exe, job, 0, SIGMA, grid, 1, "strictly increasing")
        for sigma in (0, -1, "nan", 1e200):
            invoke(exe, job, 0, sigma, GRID, 1)
        invoke(exe, job, 2, SIGMA, GRID, 1, "2-16 coordinates")
        bad = copy.deepcopy(job)
        bad["options"]["max_evaluations"] = 4096
        invoke(exe, bad, 0, SIGMA, GRID, 1, "aggregate declared")
        limited = copy.deepcopy(job)
        limited["options"]["max_evaluations"] = 1
        stopped = invoke(exe, limited, 0, SIGMA, GRID, 2)
        assert stopped["status"] == "baseline_nonconverged" and not stopped["complete"]
        assert stopped["points"] == [] and stopped["baseline_fit"]["evaluations"] == 1
        assert review(limited, stopped)["status"] == "withheld_incomplete_profile"
        # One new small sensitivity diagnostic at the actual fitted point;
        # no additional optimization or profile grid execution.
        fitted_job = copy.deepcopy(job)
        for v, z in zip(fitted_job["variables"], report["baseline_fit"]["coordinates"]):
            v["initial"] = z
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fitted.json"
            path.write_text(json.dumps(fitted_job), encoding="utf-8")
            proc = subprocess.run([exe, "--sensitivity", str(path)], capture_output=True, timeout=60)
        assert proc.returncode == 0, proc.stderr
        sensitivity = json.loads(proc.stdout)
        local = review(job, report, sensitivity=sensitivity)["local_covariance"]
        expected = SIGMA**2 * np.linalg.inv(A.T @ (W[:, None]*A))
        np.testing.assert_allclose(local["covariance_z"], expected, rtol=2e-7, atol=1e-10)
        sd = np.sqrt(np.diag(expected))
        np.testing.assert_allclose(local["correlation_z"], expected/np.outer(sd, sd), atol=2e-7)
        print("native fitted-coordinate sensitivity and offline correlation verified")


def local_reference(job, index, fixed):
    # Independent local nuisance minimization of the scalar-map reference
    # objective; starts near the known truth, never calls production code.
    free = [i for i in range(3) if i != index]
    z = TRUTH.copy()
    z[index] = fixed
    for _ in range(60):
        loss, g, j = independent_objective(job, z)
        if max(abs(g[free])) < 2e-9:
            return z
        direction = np.linalg.solve(j[:, free].T @ j[:, free], -g[free])
        for power in range(20):
            trial = z.copy()
            trial[free] += direction * 0.5**power
            if np.all(np.abs(trial) < 0.5) and independent_objective(job, trial)[0] < loss:
                z = trial
                break
        else:
            raise AssertionError("independent local reference failed to descend")
    raise AssertionError("independent local reference did not converge")


def dynamic(exe, scheme, backend, index):
    job = manufactured(scheme, backend)
    center = float(TRUTH[index])
    grid = [center - 0.05, center, center + 0.05]
    report = invoke(exe, job, index, SIGMA, grid)
    header(report, index, grid, backend)
    np.testing.assert_allclose(report["baseline_fit"]["coordinates"], TRUTH, atol=3e-6)
    for fixed, point in zip(grid, report["points"]):
        expected = local_reference(job, index, fixed)
        z = np.array(point["full_coordinates"])
        loss, gradient, _ = independent_objective(job, z)
        check_point(report, point, fixed, expected, loss, gradient, backend)
        verify_model(job, z, point["nuisance_fit"]["fitted_model"])
    offline = review(job, report)
    assert offline["status"] == "sampled_threshold_review" and not offline["confidence_interval_certified"]
    print(f"{scheme} {backend}: dynamic fixed coordinate {index}, independent conditional recovery passed")


def main():
    exe = str(Path(sys.argv[1]).resolve(strict=True))
    mode = sys.argv[2]
    assert mode in ("native", "integrated")
    backends = ("native_adjoint",) if mode == "native" else ("eonopt_trust", "eonopt_matrix_free_trust")
    assert all(capabilities(exe)["backends"][b] for b in backends)
    for backend in backends:
        quadratic(exe, backend)
    if mode == "integrated":
        dynamic(exe, "backward_euler", "eonopt_trust", 0)
        dynamic(exe, "trapezoidal", "eonopt_matrix_free_trust", 1)


if __name__ == "__main__":
    main()
