"""Standard-library-only recipe tests; no numerical solver."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from prepare_scenario import prepare, encode


def fixture():
    job = {"schema_version": 1, "backend": "native_adjoint", "variables": [{"initial": 0.25}],
           "options": {"max_evaluations": 200},
           "observations": [
               {"id": "a", "role": "training", "target": 4., "weight": 4.},
               {"id": "b", "role": "training", "target": -2., "weight": 1.},
               {"id": "c", "role": "training", "target": 7., "weight": 0.},
               {"id": "d", "role": "holdout", "target": 1e6, "weight": 1e6}]}
    recipe = {"schema_version": 1, "sigma_scale": 0.2, "missing_training_ids": ["b"],
              "standardized_errors": {"a": -1.5}}
    return job, recipe


class ScenarioTests(unittest.TestCase):
    def test_preserves_nonobservation_and_holdouts(self):
        job, recipe = fixture()
        raw, receipt_raw = prepare(encode(job), encode(recipe))
        new, receipt = json.loads(raw), json.loads(receipt_raw)
        self.assertEqual([r["id"] for r in new["observations"]], ["a", "c", "d"])
        self.assertAlmostEqual(new["observations"][0]["target"], 3.85)
        self.assertEqual(new["observations"][0]["weight"], 4.)
        self.assertEqual(new["observations"][1:], job["observations"][2:])
        self.assertEqual({k: v for k, v in new.items() if k != "observations"},
                         {k: v for k, v in job.items() if k != "observations"})
        self.assertEqual(receipt["positive_training_count"], 1)
        self.assertEqual(receipt["holdout_count"], 1)
        self.assertEqual(receipt["prepared_job_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(receipt["prepared_job_bytes"], len(raw))
        self.assertEqual([r["id"] for r in receipt["removed_training_rows"]], ["b"])
        self.assertFalse(receipt["noise_generated_randomly"])

    def test_exact_repeatability(self):
        j, r = fixture()
        a = prepare(encode(j), encode(r))
        self.assertEqual(a, prepare(encode(j), encode(r)))
        self.assertEqual(json.loads(a[1])["source_job_sha256"],
                         hashlib.sha256(encode(j)).hexdigest())

    def test_reject_holdout_unknown_and_zero_weight_perturbations(self):
        for key in ("c", "d", "unknown"):
            j, r = fixture()
            r["standardized_errors"] = {key: 1.}
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare(encode(j), encode(r))
        for key in ("d", "unknown"):
            j, r = fixture()
            r["missing_training_ids"] = [key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare(encode(j), encode(r))

    def test_reject_overlap_duplicate_and_total_information_loss(self):
        for missing, errors in ((["a"], {"a": 1.}), (["b", "b"], {}),
                                 (["a", "b"], {})):
            j, r = fixture()
            r.update(missing_training_ids=missing, standardized_errors=errors)
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                prepare(encode(j), encode(r))

    def test_reject_nonfinite_schema_and_duplicate_json(self):
        j, r = fixture()
        for sigma in (0, -1, True, 1e-200, 1e200):
            bad = copy.deepcopy(r)
            bad["sigma_scale"] = sigma
            with self.subTest(sigma=sigma), self.assertRaises(ValueError):
                prepare(encode(j), encode(bad))
        for raw in (b'{"schema_version":1,"schema_version":1}', b'{"sigma_scale":1e999}',
                    b'{"sigma_scale":NaN}', b'{}'):
            with self.assertRaises(ValueError):
                prepare(encode(j), raw)

    def test_reject_invalid_job_identity_and_weight(self):
        j, r = fixture()
        j["observations"][1]["id"] = "a"
        with self.assertRaises(ValueError):
            prepare(encode(j), encode(r))
        j, r = fixture()
        j["observations"][1]["weight"] = True
        with self.assertRaises(ValueError):
            prepare(encode(j), encode(r))

    def test_cli_exact_output_and_no_overwrite(self):
        j, r = fixture()
        expected_job, expected_receipt = prepare(encode(j), encode(r))
        script = Path(__file__).with_name("prepare_scenario.py")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source, recipe, output = root/"job.json", root/"recipe.json", root/"new.json"
            source.write_bytes(encode(j))
            recipe.write_bytes(encode(r))
            command = [sys.executable, str(script), str(source), str(recipe)]
            p = subprocess.run(command + ["--emit", "job", "--output", str(output)], capture_output=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(output.read_bytes(), expected_job)
            p = subprocess.run(command + ["--emit", "receipt"], capture_output=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout, expected_receipt)
            p = subprocess.run(command + ["--emit", "job", "--output", str(output)], capture_output=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(output.read_bytes(), expected_job)


if __name__ == "__main__":
    unittest.main()
