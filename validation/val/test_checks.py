"""Tests of the validation instruments, including rejection of corrupt data."""
import csv
import json
import math
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from accept import evaluate
from contacts import contact_stats
from curves import calibrate


class ValidationChecks(unittest.TestCase):
    def test_contact_and_approach(self):
        limit = math.radians(75)
        theta = np.array([0, .3, limit, limit-4.84e-13, limit, .5, 0])
        speed = np.array([0., 2., 0., 9.55e-7, 0., -1., 0.])
        stats = contact_stats(theta, speed, limit)
        self.assertEqual(stats["outward"], 0)
        self.assertEqual(stats["approaching_inside"], 1)
        self.assertEqual(stats["high_hits"], 2)
        self.assertEqual(stats["micro_returns"], 1)
        speed[2], speed[-1] = 9.55e-7, -9.55e-7
        self.assertEqual(contact_stats(theta, speed, limit)["outward"], 2)

    def test_axis_sign_and_offset(self):
        x, y = calibrate(dict(axis=[11, 41, 0, 1, 108, 8, -10, 90], xy=[[26, 38], [41,108]]))
        np.testing.assert_allclose(x, [.5, 1.])
        np.testing.assert_allclose(y, [60, -10])

    def test_saved_evidence_and_mutations(self):
        evidence = Path(__file__).resolve().parent/"evidence"
        if not evidence.exists():
            self.skipTest("No archived evidence")
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)/"val"
            shutil.copytree(evidence, base)
            checks = evaluate(base)
            self.assertTrue(any(r["status"] == "FAIL" and r["group"] == "paper" for r in checks))
            self.assertFalse(any(r["status"] == "FAIL" and r["group"] == "numerical" for r in checks))
            path = base/"stiff.json"
            raw = json.loads(path.read_text())
            raw["cases"]["sharma"]["eon_net_AV_mL"] += 1
            path.write_text(json.dumps(raw))
            checks = evaluate(base)
            self.assertTrue(any(r["status"] == "FAIL" and r["metric"] == "Radau_net_mL" for r in checks))
            raw["cases"]["sharma"]["eon_net_AV_mL"] = float("nan")
            path.write_text(json.dumps(raw))
            with self.assertRaises(ValueError):
                evaluate(base)


if __name__ == "__main__":
    unittest.main()
