"""Synthetic receipt regressions; no C++ timing or scalability claim."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import run_benchmark as bench
import verify_benchmark as independent
from test_driver import receipt


def synthetic_report(include=True):
    def run_one(exe, mode, scheme, rows, parameters, actions, timeout):
        out = receipt(mode, parameters, actions, rows)
        out["scheme"] = scheme
        return out
    with patch.object(bench, "run_one", side_effect=run_one):
        scenarios = [bench.scenario("unused", scheme, 100, 15, 2, 3, 1, include)
                     for scheme in ("be", "trapezoidal")]
    return {"schema_version": 2, "executable_sha256": "a"*64,
            "actions": 2, "replicates": 3, "action_vectors_retained": include,
            "scenarios": scenarios}


class ReceiptTests(unittest.TestCase):
    def test_independent_verifier_and_dimensions(self):
        report = synthetic_report()
        expected = {("be", 100, 15), ("trapezoidal", 100, 15)}
        result = independent.verify(report, expected_scenarios=expected)
        self.assertEqual(result["scenarios"], 2)
        self.assertEqual(result["raw_vector_values"], 2*3*3*3*15)
        self.assertEqual(result["max_action_difference"], 0.0)
        self.assertFalse(result["binary_digest_checked"])

    def test_raw_vectors_are_explicitly_opt_in(self):
        report = synthetic_report(False)
        self.assertNotIn("replicate_action_vectors", report["scenarios"][0])
        with self.assertRaises(ValueError):
            independent.verify(report)

    def test_tampered_vectors_and_derived_values(self):
        report = synthetic_report()
        changed = copy.deepcopy(report)
        changed["scenarios"][0]["replicate_action_vectors"]["explicit_forward"][1]["outputs"][0][0] += .1
        with self.assertRaises(ValueError):
            independent.verify(changed)
        for key in ("total_ms", "action_mean_ms", "jacobian_payload_bytes"):
            changed = copy.deepcopy(report)
            changed["scenarios"][0]["median"]["explicit_forward"][key] += 1
            with self.assertRaises(ValueError, msg=key):
                independent.verify(changed)
        changed = copy.deepcopy(report)
        changed["scenarios"][0]["cost_comparison"]["explicit_adjoint"]["estimated_equal_cost_actions"] += 1
        with self.assertRaises(ValueError):
            independent.verify(changed)

    def test_incomplete_campaign_or_duplicate(self):
        report = synthetic_report()
        expected = {("be", 100, 15), ("trapezoidal", 100, 15), ("be", 4096, 4)}
        with self.assertRaises(ValueError):
            independent.verify(report, expected_scenarios=expected)
        report["scenarios"].append(copy.deepcopy(report["scenarios"][0]))
        with self.assertRaises(ValueError):
            independent.verify(report)

    def test_binary_digest_check(self):
        report = synthetic_report()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"synthetic-binary"
            path.write_bytes(b"test bytes only")
            report["executable_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertTrue(independent.verify(report, path)["binary_digest_checked"])
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                independent.verify(report, path)


if __name__ == "__main__":
    unittest.main()
