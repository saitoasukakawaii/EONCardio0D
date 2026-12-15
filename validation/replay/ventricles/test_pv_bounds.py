import math
import unittest

from pv_bounds import bracket, elastance, feasible_scale, robustness, run, series, summary


def row(lo, hi, sweep):
    return dict(lo_ml=lo, hi_ml=hi, sweep_ml=sweep, t_s=0.)


class Mechanics(unittest.TestCase):
    def test_projection(self):
        # 0 <= V0 <= 2 and -4+2k <= V0 <= -2+2k.
        rows = [row(0, 2, 0), row(-4, -2, 2)]
        self.assertEqual(feasible_scale(rows), (1., 3.))
        self.assertEqual(feasible_scale(rows[::-1]), (1., 3.))
        self.assertEqual(summary(rows, 0, 1)["compatible"], 2)
        self.assertEqual(summary(rows, 0, 0)["gap_ml"], 2)
        self.assertEqual(feasible_scale(rows+[row(1, 1, 0)]), (1.5, 2.5))

    def test_contradictions(self):
        rows = [row(0, 0, 0), row(1, 1, 1), row(1, 1, -1)]
        self.assertIsNone(feasible_scale(rows))
        self.assertIsNone(feasible_scale([row(0, 0, 1), row(1, 1, 1)]))
        self.assertEqual(robustness(rows, 0, True),
                         dict(loo_fixed=0, loo_free_v0=1, loo_joint=3))

    def test_sampling(self):
        data = series([(0, 8), (1, 4), (2, 10)])
        self.assertEqual(bracket(data, .25), (4, 7, 8))
        self.assertEqual(bracket(data, 1.), (4, 4, 4))
        for t in (-1., 2.1):
            with self.assertRaises(ValueError):
                bracket(data, t)
        with self.assertRaises(ValueError):
            series([(0, 8), (0, 4)])

    def test_activation(self):
        lv = dict(activation="cosine", Ep=.1, Ea=2.4, rise=.25, fall=.125, start=.875)
        for t, e in ((.875, .1), (0, 1.3), (.125, 2.5), (.1875, 1.3), (.5, .1)):
            self.assertAlmostEqual(elastance(lv, t), e)

    def test_invalid_tolerance(self):
        for bad in (-1, math.nan, math.inf):
            with self.assertRaises(ValueError):
                list(run(dp=bad))

    def test_paired_observations(self):
        samples = list(run(samples=True))
        self.assertEqual(len(samples), 2*(21+29+19+29+19))
        r = next(x for x in samples if x["model"] == "ks_simple" and abs(x["t_s"]-.89213)<1e-5)
        self.assertAlmostEqual(r["lo_ml"], 119.6-2-(31*140/501+1-1)/.1)
        self.assertEqual(r["sweep_ml"], 0.)
        self.assertTrue(-14 < min(x["sweep_ml"] for x in samples) < -13)

    def test_archived_inputs(self):
        for dp, dv in ((1, 2), (2, 3)):
            data = list(run(dp, dv))
            self.assertEqual(len(data), 18)
            for r in data:
                if r["model"] == "ks_full":
                    self.assertEqual(r["any_scale"], "no")
                    if r["k"] == 0:
                        self.assertEqual(r["loo_joint"], 0)
                if r["model"] == "sharma":
                    self.assertLess(r["lower_ml"], 0)
                    self.assertTrue(0 < r["upper_ml"] < 5)
                    self.assertEqual(r["loo_fixed"], 0)
                if r["model"] == "joint_sharma":
                    self.assertEqual(r["compatible"], 19)


if __name__ == "__main__":
    unittest.main()
