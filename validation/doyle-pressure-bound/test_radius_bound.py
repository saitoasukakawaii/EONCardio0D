import unittest
from fractions import Fraction as F

from moment import limits
from radius_bound import ceiling, excluded_radius


class RadiusTest(unittest.TestCase):
    def test_zero_tightens_06f(self):
        self.assertLess(ceiling(F(0)), limits()["Pp_ceiling_mmHg"])

    def test_grid_bracket(self):
        r = excluded_radius()
        self.assertEqual(r, F(165, 10000))
        self.assertLess(ceiling(r), F("12.35"))
        self.assertGreaterEqual(ceiling(r+F(1, 10000)), F("12.35"))

    def test_interval_encloses_perturbed_filling(self):
        r = F(".1")
        for sign in (-1, 1):
            local = limits(F("1.2")*(1+sign*r), F(".028")*(1-r), F(".7")*(1-r))
            self.assertLessEqual(local["Pp_ceiling_mmHg"], ceiling(r))

    def test_invalid_radius(self):
        for bad in (F(-1), .05, F(".11")):
            with self.assertRaises(ValueError):
                ceiling(bad)
