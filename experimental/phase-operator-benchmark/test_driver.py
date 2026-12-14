"""Driver-only regressions using synthetic receipts; no solver performance claims."""
import copy
import unittest
from unittest.mock import patch

import run_benchmark as bench


def receipt(mode, parameters=4, actions=2, rows=100):
    return {
        "schema_version": 2, "mode": mode, "scheme": "be", "rows": rows,
        "parameters": parameters, "nodes": 3 if parameters <= 15 else 13,
        "actions": actions, "setup_ms": 2.0,
        "assembly_ms": 12.0 if mode != "matrix_free" else 0.0,
        "action_total_ms": 2.0 if mode != "matrix_free" else 8.0,
        "jacobian_payload_bytes": rows*parameters*8 if mode != "matrix_free" else 0,
        "peak_process_rss_bytes": 4096,
        "warmup": [0.5]*parameters, "outputs": [[1.0]*parameters for _ in range(actions)],
    }


class DriverTests(unittest.TestCase):
    def test_dimensions_and_exact_agreement(self):
        for n in bench.PARAMETERS:
            reference = receipt("explicit_adjoint", n)
            for mode in bench.MODES:
                candidate = receipt(mode, n)
                self.assertIs(bench.validate_result(candidate, mode, "be", 100, n, 2), candidate)
                self.assertEqual(bench.compare(reference, candidate), 0.0)

    def test_shape_and_numerical_mismatch(self):
        reference = receipt("explicit_forward")
        candidate = copy.deepcopy(reference)
        candidate["outputs"][0].pop()
        with self.assertRaises(ValueError):
            bench.compare(reference, candidate)
        with self.assertRaises(ValueError):
            bench.validate_result(candidate, "explicit_forward", "be", 100, 4, 2)
        candidate = copy.deepcopy(reference)
        candidate["outputs"][0][0] += 1e-4
        with self.assertRaises(ValueError):
            bench.compare(reference, candidate)

    def test_reject_invalid_metadata(self):
        for key, invalid in (("schema_version", 1), ("nodes", 13), ("setup_ms", -1.0),
                             ("action_total_ms", float("inf")), ("jacobian_payload_bytes", 0)):
            candidate = receipt("explicit_adjoint")
            candidate[key] = invalid
            with self.assertRaises(ValueError, msg=key):
                bench.validate_result(candidate, "explicit_adjoint", "be", 100, 4, 2)
        candidate = receipt("matrix_free")
        candidate["warmup"][0] = float("nan")
        with self.assertRaises(ValueError):
            bench.validate_result(candidate, "matrix_free", "be", 100, 4, 2)

    def test_three_way_order_and_estimated_crossing(self):
        calls = []

        def run_one(exe, mode, scheme, rows, parameters, actions, timeout):
            calls.append(mode)
            return receipt(mode, parameters, actions, rows)

        with patch.object(bench, "run_one", side_effect=run_one):
            result = bench.scenario("unused", "be", 100, 15, 2, 3, 1)
        expected = [mode for i in range(3) for mode in bench.MODES[i:]+bench.MODES[:i]]
        self.assertEqual(calls, expected)
        self.assertEqual(set(result["median"]), set(bench.MODES))
        self.assertEqual(result["max_action_difference"], 0.0)
        self.assertEqual(result["cost_comparison"]["explicit_forward"]["estimated_equal_cost_actions"], 4.0)
        self.assertAlmostEqual(result["cost_comparison"]["explicit_forward"]["explicit_over_matrix_free_total_ratio"], 1.6)

    def test_missing_memory_and_no_crossing(self):
        a = receipt("matrix_free")
        a["peak_process_rss_bytes"] = None
        self.assertIsNone(bench.summarize([a, a], 2)["peak_process_rss_bytes"])
        with self.assertRaises(ValueError):
            bench.summarize([a, receipt("matrix_free")], 2)
        summary = bench.summarize([a], 2)
        self.assertIsNone(bench.cost_model(summary, summary)["estimated_equal_cost_actions"])

    def test_reject_inconsistent_third_path(self):
        def run_one(exe, mode, scheme, rows, parameters, actions, timeout):
            candidate = receipt(mode, parameters, actions, rows)
            if mode == "explicit_forward":
                candidate["outputs"][0][0] += 0.1
            return candidate

        with patch.object(bench, "run_one", side_effect=run_one):
            with self.assertRaises(ValueError):
                bench.scenario("unused", "be", 100, 4, 2, 1, 1)


if __name__ == "__main__":
    unittest.main()
