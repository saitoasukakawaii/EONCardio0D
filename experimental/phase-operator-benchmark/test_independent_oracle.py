"""Independent-oracle tests only; do not run the native C++ solver."""
import copy
import math
import unittest
from unittest.mock import patch

import independent_oracle as oracle


class OracleTests(unittest.TestCase):
    def test_analytic_two_storage_equilibrium(self):
        for scheme in ("be", "trapezoidal"):
            # Two directed edges, one open; one fixed-pressure equilibrium.
            orbit = oracle.orbit([2., 4.], [[2., 3.]], [[1., .5]],
                                 [[True, False]], 20., scheme, (1.,), 40)
            pressure = (20.-1.-.5)/5.
            for volume, p, flow, net in orbit[0]:
                self.assertAlmostEqual(volume[0], 1.+2.*pressure, places=10)
                self.assertAlmostEqual(volume[1], .5+3.*pressure, places=10)
                for q in p:
                    self.assertAlmostEqual(q, pressure, places=10)
                for q in flow+net:
                    self.assertAlmostEqual(q, 0., places=10)
            # Check a log-compliance derivative independently at equilibrium.
            def observe(delta):
                return oracle.orbit([2., 4.], [[2.*math.exp(.8*delta), 3.]],
                                    [[1., .5]], [[True, False]], 20., scheme,
                                    (1.,), 40)[0][0][1][0]
            eps = 1e-5
            fd = (observe(eps)-observe(-eps))/(2*eps)
            self.assertAlmostEqual(fd, -pressure*.8*2./5., places=8)

    def test_all_bounded_native_benchmark_scenarios_reference_only(self):
        maximum = 0.
        for p, rows in ((4,100), (15,100), (64,100), (4,4096)):
            for scheme in ("be", "trapezoidal"):
                values, refinement = oracle.reference_actions(p, rows, scheme, 4)
                self.assertEqual(len(values), 5)
                self.assertTrue(all(len(v)==p for v in values))
                self.assertLess(refinement, 2e-7)
                maximum = max(maximum, refinement)
                print(f"reference_only scheme={scheme} rows={rows} parameters={p} fd_refinement={refinement:.17g}")
        print(f"reference_only_scenarios=8 max_fd_refinement={maximum:.17g}")

    def test_shared_wrong_native_result_is_rejected(self):
        ref, _ = oracle.reference_actions(4, 100, "be", 2)
        record = {"warmup": ref[0], "outputs": ref[1:]}
        report = {"schema_version":2,"action_vectors_retained":True,
                  "actions":2,"replicates":1,"scenarios":[{
                      "parameters":4,"rows":100,"nodes":3,"scheme":"be",
                      "replicate_action_vectors":{mode:[copy.deepcopy(record)] for mode in oracle.MODES}}]}
        result = oracle.verify_report(report)
        self.assertEqual(result["max_native_fd_difference"], 0.)
        # Even all three agreeing on a wrong result must fail the oracle.
        for mode in oracle.MODES:
            report["scenarios"][0]["replicate_action_vectors"][mode][0]["outputs"][0][0] += .1
        with self.assertRaisesRegex(ValueError,"mismatch"):
            oracle.verify_report(report)

    def test_invalid_shape_and_duplicate_rejected(self):
        ref, error = oracle.reference_actions(4, 100, "be", 1)
        record = {"warmup":ref[0],"outputs":ref[1:]}
        case = {"parameters":4,"rows":100,"nodes":3,"scheme":"be",
                "replicate_action_vectors":{mode:[copy.deepcopy(record)] for mode in oracle.MODES}}
        report = {"schema_version":2,"action_vectors_retained":True,"actions":1,
                  "replicates":1,"scenarios":[case, copy.deepcopy(case)]}
        with patch.object(oracle,"reference_actions",return_value=(ref,error)):
            with self.assertRaisesRegex(ValueError,"duplicate"):
                oracle.verify_report(report)
            report["scenarios"].pop()
            case["replicate_action_vectors"]["matrix_free"][0]["warmup"].pop()
            with self.assertRaisesRegex(ValueError,"dimension"):
                oracle.verify_report(report)


if __name__ == "__main__":
    unittest.main()
