import unittest
from fractions import Fraction as F

from bound import certificate


class BoundTest(unittest.TestCase):
    def test_rebuild_volumes_in_ml_and_seconds(self):
        # Direct compartment budget at simultaneous lower target limits.
        q = F("35.91") / F(".78")
        pp = F("12.35")
        pv = pp + F(".06")*F("2.9")*q
        pa = pv + F(".06")*F("19.53")*q
        vascular = 4107 + F("1.8")*pa + 25*pv + F("7.68")*pp
        diastolic = 28*(pp - F(".3")*F("35.91")/F("7.68")
                        - F(".06")*F("1.2")*q/F(".7"))
        systolic = F("178.6") - F("35.91")
        required = vascular + (7*diastolic + 3*systolic)/10
        result = certificate()
        self.assertEqual(required-5000, result["inventory_deficit_ml"])
        self.assertEqual(pp-(required-5000)/F("54.08"), result["Pp_ceiling_mmHg"])
        self.assertTrue(result["excluded"])

    def test_strict_boundary(self):
        limit = certificate()["necessary_relative_tolerance"]
        self.assertEqual(certificate(limit)["inventory_deficit_ml"], 0)
        self.assertFalse(certificate(limit)["excluded"])
        self.assertTrue(certificate(limit-F(1, 10**12))["excluded"])
        self.assertFalse(certificate(F(".06"))["excluded"])
        self.assertFalse(certificate(rc_floor=F(15))["excluded"])

    def test_input_domain(self):
        with self.assertRaises(TypeError):
            certificate(.05)
        for invalid in (F(-1), F(1)):
            with self.assertRaises(ValueError):
                certificate(invalid)


if __name__ == "__main__":
    unittest.main()
