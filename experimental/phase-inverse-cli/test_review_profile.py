"""Lightweight synthetic review fixtures; no native numerical solve."""
import copy
import math
import unittest

import numpy as np
from review_profile import review, threshold_runs
from test_profile_likelihood import quadratic_case, A, W, TRUE, GRID, SIGMA
from test_sensitivity_analysis import fixture


def make_fit(job, z, free):
    residual = A @ (np.array(z) - TRUE)
    g = A.T @ (W * residual)
    pg = max(abs(z[i] - np.clip(z[i]-g[i], job["variables"][i]["lower"],
                                job["variables"][i]["upper"])) for i in free)
    model = {k: copy.deepcopy(job[k]) for k in
             ("nodes", "branches", "phases", "inventory_ml", "scheme")}
    for i, s in enumerate(model["phases"][0]["storage"]):
        s["reference_volume"] += job["variables"][i]["scale"] * z[i]
    obs = []
    for i, row in enumerate(job["observations"]):
        y = row["target"] + float(residual[i]) if i < 2 else 12.0
        obs.append({**{k: row[k] for k in ("id", "role", "weight", "target")},
                    "predicted": y, "residual": y-row["target"]})
    return dict(schema_version=1, backend=job["backend"], converged=True, stationary=True,
                status="converged", coordinates=[float(z[i]) for i in free],
                gradient=[float(g[i]) for i in free], projected_gradient_inf=float(pg),
                gradient_tolerance=1e-8, data_loss=0.5*float(residual @ (W*residual)),
                regularization_loss=0.0, observations=obs, fitted_model=model)


def sample():
    job = quadratic_case("native_adjoint")
    z = TRUE.tolist()
    baseline = make_fit(job, z, [0, 1])
    h = A.T @ (W[:, None]*A)
    points = []
    for x in GRID:
        y = float(np.clip(TRUE[1]-h[1, 0]/h[1, 1]*(x-TRUE[0]), -0.2, 0.2))
        fit = make_fit(job, [x, y], [1])
        delta = fit["data_loss"]-baseline["data_loss"]
        points.append(dict(status="stationary_local_point", fixed_coordinate=x,
                           full_coordinates=[x, y], nuisance_fit=fit, delta_data_loss=delta,
                           minus_two_log_likelihood_ratio=2*delta/SIGMA**2,
                           roundoff_clamped=False))
    report = dict(schema_version=1, format="eon-phase-profile-likelihood",
                  scope="local_stationary_grid_not_global_or_confidence_interval",
                  noise_model="independent_gaussian_variance_sigma_squared_over_positive_weight",
                  sigma_scale=SIGMA, fixed_coordinate_index=0, nuisance_indices=[1],
                  requested_grid=list(GRID), complete=True, status="complete_local_grid",
                  baseline_fit=baseline, points=points)
    j = np.sqrt(W)[:, None]*A
    singular = np.linalg.svd(j, compute_uv=False)
    sens = fixture(j.tolist(), 2, singular.tolist())
    sens["scheme"] = job["scheme"]
    sens["variables"] = [{**{k: v[k] for k in
                           ("kind", "name", "phase", "scale", "lower", "upper", "penalty")},
                          "z": coordinate} for v, coordinate in zip(job["variables"], z)]
    sens["training_observations"] = [
        {**{k: row[k] for k in ("id", "phase", "step", "kind", "name", "weight", "target")},
         "predicted": pred["predicted"]}
        for row, pred in zip(job["observations"][:2], baseline["observations"][:2])]
    return job, report, sens


class ReviewTests(unittest.TestCase):
    def test_two_crossings(self):
        job, report, _ = sample()
        out = review(job, report, .10)
        self.assertFalse(out["confidence_interval_certified"])
        self.assertEqual(out["status"], "sampled_threshold_review")
        run, = out["compatible_sample_runs"]
        self.assertEqual(run["sample_indices"], [1])
        self.assertEqual(run["left"]["crossing_bracket"], GRID[:2])
        self.assertEqual(run["right"]["crossing_bracket"], GRID[1:])
        for side in ("left", "right"):
            a, b = run[side]["crossing_bracket"]
            self.assertLessEqual(a, run[side]["linear_crossing_estimate"])
            self.assertLessEqual(run[side]["linear_crossing_estimate"], b)

    def test_bounds(self):
        job, report, _ = sample()
        run, = review(job, report)["compatible_sample_runs"]
        self.assertEqual(run["sample_indices"], [0, 1, 2])
        self.assertEqual(run["left"]["status"], "parameter_bound")
        self.assertEqual(run["right"]["status"], "parameter_bound")
        self.assertIsNone(run["left"]["linear_crossing_estimate"])

    def test_equivalent_storage_order(self):
        job, report, _ = sample()
        job["phases"][0]["storage"].reverse()
        self.assertEqual(review(job, report)["status"], "sampled_threshold_review")

    def test_disconnected_and_unsampled(self):
        runs = threshold_runs([-2., -1., 0., 1., 2.], [0., 1., 2., 1., 0.], -3., 2., 1.)
        self.assertEqual([r["sample_indices"] for r in runs], [[0, 1], [3, 4]])
        self.assertEqual(runs[0]["left"]["status"], "grid_edge")
        self.assertEqual(runs[0]["right"]["linear_crossing_estimate"], -1.)
        self.assertEqual(runs[1]["left"]["linear_crossing_estimate"], 1.)
        self.assertEqual(runs[1]["right"]["status"], "parameter_bound")
        self.assertEqual(threshold_runs([0., 1.], [2., 3.], 0., 1., 1.), [])

    def test_correlation(self):
        job, report, sens = sample()
        local = review(job, report, sensitivity=sens)["local_covariance"]
        expected = SIGMA**2 * np.linalg.inv(A.T @ (W[:, None]*A))
        np.testing.assert_allclose(local["covariance_z"], expected, atol=1e-12)
        sd = np.sqrt(np.diag(expected))
        np.testing.assert_allclose(local["correlation_z"], expected/np.outer(sd, sd), atol=1e-12)
        self.assertEqual(local["rank"], 2)
        self.assertTrue(all(x["crosses_bounds"] for x in local["wald_intervals_z"]))

    def test_rank_deficient(self):
        job, report, sens = sample()
        sens["weighted_jacobian"] = [[1., 1.], [0., 0.]]
        singular = math.sqrt(2.)
        sens["data_rank"] = dict(rank=1, nullity=1, singular_values=[singular, 0.], cutoff=1e-8*singular)
        local = review(job, report, sensitivity=sens)["local_covariance"]
        self.assertIsNone(local["covariance_z"])
        self.assertIsNone(local["correlation_z"])

    def test_incomplete_withheld(self):
        job, report, sens = sample()
        report.update(complete=False, status="incomplete_local_grid")
        out = review(job, report, sensitivity=sens)
        self.assertEqual(out["status"], "withheld_incomplete_profile")
        self.assertIsNone(out["ratios"])
        self.assertIsNone(out["compatible_sample_runs"])
        self.assertIsNone(out["local_covariance"])

    def test_reject_report_mutations(self):
        job, report, _ = sample()
        for mutate in (
                lambda r: r["points"][0].update(minus_two_log_likelihood_ratio=0.),
                lambda r: r["points"][0]["full_coordinates"].__setitem__(0, -0.49),
                lambda r: r["points"][0]["nuisance_fit"].update(data_loss=0.),
                lambda r: r["points"][0]["nuisance_fit"]["observations"][2].update(weight=0.),
                lambda r: r["baseline_fit"]["fitted_model"]["branches"][0].update(resistance=7.),
                lambda r: r["baseline_fit"].update(projected_gradient_inf=1.),
                lambda r: r["baseline_fit"].update(gradient_tolerance=1.),
                lambda r: r.update(complete=False),
                lambda r: r["points"].pop()):
            bad = copy.deepcopy(report)
            mutate(bad)
            with self.assertRaises(ValueError):
                review(job, bad)

    def test_reject_wrong_sensitivity(self):
        job, report, sens = sample()
        for mutate in (lambda s: s["variables"][0].update(z=0.),
                       lambda s: s["training_observations"][0].update(step=1),
                       lambda s: s["training_observations"][0].update(predicted=5.),
                       lambda s: s.update(scheme="backward_euler")):
            bad = copy.deepcopy(sens)
            mutate(bad)
            with self.assertRaises(ValueError):
                review(job, report, sensitivity=bad)


if __name__ == "__main__":
    unittest.main()
