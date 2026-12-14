"""Independent algebraic fixtures for local information and covariance."""
import copy
import json
import unittest

import numpy as np
from analyze_sensitivity import analyze, decode


def fixture(matrix, rank, singular_values):
    m, n = len(matrix), len(matrix[0])
    return {"schema_version": 1, "format": "eon-phase-data-sensitivity",
            "evaluation_point": "job_initial_coordinates", "optimizer_executed": False,
            "jacobian_convention": "sqrt(weight)*d_prediction/d_z",
            "variables": [{"kind":"compliance", "name":f"C{i}", "phase":"*", "z":0.,
                           "lower":-10., "upper":10., "scale":1., "penalty":0.} for i in range(n)],
            "training_observations": [{"id":f"o{i}", "phase":"rest", "step":i,
                                      "kind":"pressure", "name":"a", "weight":1.,
                                      "target":0., "predicted":0.} for i in range(m)],
            "weighted_jacobian": matrix, "relative_cutoff":1e-8, "absolute_cutoff":0.,
            "data_rank":{"rank":rank, "nullity":n-rank, "singular_values":singular_values,
                         "cutoff":1e-8*singular_values[0]}}


class AnalysisTests(unittest.TestCase):
    def test_full_rank(self):
        r = fixture([[2., 0.], [0., 4.], [0., 0.]], 2, [4., 2.])
        out = analyze(r, 2.)
        np.testing.assert_allclose(out["weighted_gauss_newton"], [[4,0],[0,16]])
        np.testing.assert_allclose(out["fisher_information"], [[1,0],[0,4]])
        np.testing.assert_allclose(out["covariance_z"], [[1,0],[0,.25]])
        self.assertAlmostEqual(out["intervals_z"][0]["upper"], 1.959963984540054)
        self.assertFalse(out["intervals_z"][0]["crosses_bounds"])

    def test_correlated(self):
        r = fixture([[1., 1.], [0., 1.]], 2, [(5**.5+1)/2, (5**.5-1)/2])
        out = analyze(r, 1.)
        np.testing.assert_allclose(out["covariance_z"], [[2,-1],[-1,1]], atol=1e-12)

    def test_no_noise_model(self):
        out = analyze(fixture([[2.]], 1, [2.]))
        self.assertIsNone(out["fisher_information"])
        self.assertIsNone(out["covariance_z"])

    def test_rank_deficient(self):
        for r in [fixture([[3.,4.]], 1, [5.]), fixture([[0.,0.],[0.,0.]], 0, [0.,0.])]:
            out = analyze(r, 1.)
            self.assertIsNone(out["covariance_z"])
            self.assertIn("rank deficient", out["covariance_unavailable_reason"])

    def test_bounds_and_penalty(self):
        r = fixture([[1.]], 1, [1.])
        r["variables"][0]["z"] = 10.
        self.assertIsNone(analyze(r,1.)["covariance_z"])
        r["variables"][0].update(z=0., penalty=1.)
        self.assertIsNone(analyze(r,1.)["covariance_z"])
        r["variables"][0].update(penalty=0., lower=-.2, upper=.2)
        self.assertTrue(analyze(r,1.)["intervals_z"][0]["crosses_bounds"])

    def test_reject_inconsistent_report(self):
        base = fixture([[2.]], 1, [2.])
        for mutate in [lambda r:r["data_rank"].update(rank=0),
                       lambda r:r["data_rank"].update(singular_values=[3.]),
                       lambda r:r["training_observations"][0].update(weight=0.),
                       lambda r:r.update(weighted_jacobian=[[float("nan")]]),
                       lambda r:r["variables"][0].update(scale=0.)]:
            r = copy.deepcopy(base)
            mutate(r)
            with self.assertRaises(ValueError):
                analyze(r,1.)
        with self.assertRaises(ValueError):
            decode(b'{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            decode(b'{"a":NaN}')

    def test_zero_weight_and_noise_scale(self):
        r = fixture([[3.],[0.]], 1, [3.])
        r["training_observations"][1]["weight"] = 0.
        self.assertAlmostEqual(analyze(r,2.)["covariance_z"][0][0], 4/9)
        r["weighted_jacobian"][1][0] = 1.
        with self.assertRaisesRegex(ValueError, "zero-weight"):
            analyze(r,2.)


if __name__ == "__main__":
    unittest.main()
