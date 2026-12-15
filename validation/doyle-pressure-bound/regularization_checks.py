"""Numerical checks for 06J."""
from itertools import product
import unittest
import numpy as np

from design import BASE, EXTRA, independent, refit
from regularization import NORMAL, direct_intervals, local_sd


class RegularizationChecks(unittest.TestCase):
    def test_null_direction(self):
        j = np.array([[2., 0.]])
        self.assertIsNone(local_sd(j, .02, None))
        np.testing.assert_allclose(local_sd(j, .02, .1), [1/np.sqrt(10100), .1])

    def test_flat_full_rank(self):
        np.testing.assert_allclose(local_sd(np.diag([1., 2.]), .02, None), [.02, .01])

    def test_all_observation_corners(self):
        z = np.array([.01, .02, -.04, -.06, .03, -.04, -.03])
        y = np.log(independent(z))
        noise = np.zeros((64, len(y)))
        cols = [(BASE+EXTRA).index(k) for k in ("PAs", "Ppa", "Pp", "SVl", "LVEDV", "LVEDP")]
        noise[:, cols] = list(product((-1, 1), repeat=6))
        data = y+noise*.02*NORMAL.inv_cdf(1-.05/12)
        lo, hi = direct_intervals(data, .02)
        truth = (1+z[[1, 3, 5]])*[.007, 2.9, .028]
        self.assertTrue(np.all(lo <= truth+1e-7) and np.all(hi >= truth-1e-7))
        np.testing.assert_allclose(np.max(lo, axis=0), truth, rtol=1e-6)
        np.testing.assert_allclose(np.min(hi, axis=0), truth, rtol=1e-6)

    def test_incompatible_pressure_bands(self):
        y = np.zeros(13)
        y[BASE.index("Ppa")] = -1
        with self.assertRaises(ValueError):
            direct_intervals(y, .005)
        y[BASE.index("Ppa")] = 0
        self.assertEqual(direct_intervals(y, .005)[0][1], 0)

    def test_invalid_inputs(self):
        for bad in (-1., np.nan, np.inf):
            with self.assertRaises(ValueError):
                refit(np.zeros(13), [], penalty=bad)
            with self.assertRaises(ValueError):
                direct_intervals(np.zeros(13), bad)


if __name__ == "__main__":
    unittest.main()
