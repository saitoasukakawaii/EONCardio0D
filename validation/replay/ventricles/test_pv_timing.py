import math
import unittest

import pv_bounds
from pv_timing import intervals, run


class Timing(unittest.TestCase):
    def test_disconnected_and_singleton(self):
        pressure = ((0, 1, 2), (0, 2, 0))
        row = dict(t_s=1, pressure_mmhg=2, elastance=1, lo_ml=-1.5, hi_ml=-.5)
        self.assertEqual(intervals(pressure, [row], 1, 0), [(-.75, -.25), (.25, .75)])
        self.assertEqual(intervals(pressure, [row], 1, None), [(-1, 1)])
        row.update(lo_ml=0, hi_ml=0)
        self.assertEqual(intervals(pressure, [row], 1, 0), [(0, 0)])
        with self.assertRaises(ValueError):
            intervals(pressure, [row], 1.01, 0)

    def test_free_reference(self):
        # V0 = -shift and V0 = shift - 0.25 meet only at +0.125.
        pressure = ((0, 1, 2), (0, 1, 0))
        rows = [dict(t_s=t, pressure_mmhg=.5, elastance=1, lo_ml=v, hi_ml=v)
                for t, v in ((.5, 0), (1.5, -.25))]
        self.assertEqual(intervals(pressure, rows, .5, None), [(.125, .125)])
        self.assertEqual(intervals(pressure, rows, .5, 0), [])

    def test_zero_window_matches_original(self):
        base = {r["model"]: r for r in pv_bounds.run() if r["mode"] == "linear" and not r["k"]}
        for r in run(0):
            ref = base[r["model"]]
            self.assertEqual(r["retained"], ref["total"])
            self.assertEqual(r["zero_ok"], ref["gap_ml"] == 0 if r["policy"] == "free"
                             else ref["compatible"] == ref["total"])

    def test_archive(self):
        for dp, dv in ((1, 2), (2, 3)):
            data = list(run(20, dp, dv))
            self.assertEqual(len(data), 10)
            for r in data:
                if "sharma" not in r["model"]:
                    self.assertEqual(r["retained"], r["total"]-2)
                    self.assertEqual(r["intervals"], 0)
                else:
                    self.assertEqual(r["retained"], 19)
                    self.assertEqual(r["intervals"], int(r["policy"] == "free"
                                                         or r["model"] == "joint_sharma"))
        fixed = next(r for r in run() if r["model"] == "joint_sharma" and r["policy"] == "fixed")
        self.assertAlmostEqual(fixed["min_ms"], -1.84624057)
        self.assertAlmostEqual(fixed["max_ms"], .19888441)

    def test_invalid_window(self):
        for width in (-1, math.inf, math.nan, 500):
            with self.assertRaises(ValueError):
                list(run(width))


if __name__ == "__main__":
    unittest.main()
