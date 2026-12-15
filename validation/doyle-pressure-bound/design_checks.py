"""Run after installing the pinned numerical dependencies."""
import unittest

import numpy as np

from design import BASE, EXTRA, assess, independent, load_points, observe, sensitivity


class DesignChecks(unittest.TestCase):
    def test_no_duplicate_summaries(self):
        self.assertEqual(len(BASE), 6)
        self.assertFalse({"COl", "PAmean"}.intersection(BASE))
        self.assertEqual(len(set(EXTRA)), 7)

    def test_rank_and_uncertainty(self):
        j = np.vstack([np.eye(7)[:6], np.eye(7)[6], np.zeros((6, 7))])
        self.assertIsNone(assess(j, ())["sd_at_one_percent"])
        self.assertIsNone(assess(j, (EXTRA[1],))["sd_at_one_percent"])
        np.testing.assert_allclose(assess(j, (EXTRA[0],))["sd_at_one_percent"], .01)

    def test_independent_signals_and_jacobian(self):
        z = np.array([.01, .02, -.04, -.06, .03, -.04, -.03])
        np.testing.assert_allclose(observe(z), independent(z), rtol=1e-6)
        j = sensitivity(z, 1e-5)
        self.assertEqual(assess(j, ())["rank"], 6)
        self.assertEqual(assess(j, ("LVEDP",))["rank"], 7)
        np.testing.assert_allclose(j[6+EXTRA.index("duration_d")],
                                   np.eye(7)[6]/(1+z[6]), atol=1e-8)

    def test_stale_receipt(self):
        with self.assertRaises(ValueError):
            load_points({"source_sha256_lf": "stale"})


if __name__ == "__main__":
    unittest.main()
