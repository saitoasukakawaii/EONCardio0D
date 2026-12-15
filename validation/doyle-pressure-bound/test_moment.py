import math
import unittest
from fractions import Fraction as F

from moment import limits


class FillingTest(unittest.TestCase):
    def test_conservative_integral_bounds_in_seconds(self):
        outflow = limits()["outflow_moment_min"]
        x = .546*(1/28+1/6.912)/.072
        self.assertLess(float(outflow), 1/x-1/math.expm1(x))
        self.assertGreater(outflow, F(".389"))
        self.assertLess(limits()["inflow_moment_max"], F(".615"))

    def test_rounded_weaker_bound_still_excludes(self):
        # mL and seconds, rounding the moment bounds outward.
        ceiling = (197.4/28 + 39.69*(.072/.546-.389/28+.3*(.615-.389)/6.912))
        self.assertLess(ceiling, 12.35)
        self.assertLess(float(limits()["Pp_ceiling_mmHg"]), ceiling)
        self.assertGreater(limits()["Pp_ceiling_mmHg"], F("12.1212"))
        self.assertEqual(limits()["Pp_required_mmHg"], F("12.35"))
