import unittest
from fractions import Fraction as F

from joint import classify, envelope

ONE = (F(1),)*2


class JointBoundTest(unittest.TestCase):
    def test_nominal_and_contact(self):
        lo, hi = bounds = envelope(ONE, ONE)
        self.assertEqual(lo, F("5009.94550725"))
        self.assertEqual(hi, F(3817163, 750))
        self.assertEqual(classify(bounds, (F(4950), F(5000))), "insufficient_inventory")
        for v in (lo, hi):
            self.assertEqual(classify(bounds, (v, v)), "unresolved")
        self.assertEqual(classify(bounds, (hi+1, hi+2)), "excess_inventory")

    def test_pressure_conflict_and_exact_corner(self):
        # At Qmin and Pmin the upper Ppa band is just attained.
        limit = (F("16.8")-F("12.35"))/(F("1.5")*F("2.774"))
        self.assertIsNotNone(envelope(ONE, (limit,)*2))
        empty = envelope(ONE, (limit+F(1, 10**10),)*2)
        self.assertEqual(classify(empty, (F(5000),)*2), "pressure_flow_conflict")

    def test_joint_box_and_low_compliance(self):
        wide = F(".90"), F("1.10")
        lo, hi = envelope(wide, wide)
        self.assertEqual(lo, F(89565001289, 18000000))
        self.assertAlmostEqual(float(hi), 5102.785671794872)
        self.assertEqual(envelope((F(".3"),)*2, ONE)[0], F("4922.084876"))
        self.assertEqual(classify((lo, hi), (F(5000),)*2), "unresolved")

    def test_invalid_intervals(self):
        for pair in [(F(1), F(".9")), (F(0), F(1))]:
            with self.assertRaises(ValueError):
                envelope(pair, ONE)
        with self.assertRaises(TypeError):
            classify(None, (5000., 5100.))
