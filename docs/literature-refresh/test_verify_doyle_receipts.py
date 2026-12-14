"""Independent fixture repositories; no solver or network access."""
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from verify_doyle_receipts import audit_receipt, parse_receipt, RUN_PREFIX


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Receipt fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        (self.repo / "kernel.cpp").write_text("original\n")
        self.git("add", "kernel.cpp")
        self.git("commit", "-qm", "accepted")
        self.accepted = self.git("rev-parse", "HEAD")
        self.blob = self.git("rev-parse", "HEAD:kernel.cpp")
        self.receipt = {"schema_version": 1, "pr": 133, "run_id": 42,
                        "run_url": RUN_PREFIX + "42", "scope": "synthetic test",
                        "limitations": ["no clinical validation"],
                        "producing_head": self.accepted, "tested_merge_sha": self.accepted,
                        "accepted_main_merge_sha": self.accepted,
                        "selected_matching_git_blob_sha1": {"kernel.cpp": self.blob},
                        "platform": {"ubuntu-24.04": {"job_id": 1}, "windows-2022": {"job_id": 2}}}

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args]).decode().strip()

    def changed(self):
        (self.repo / "kernel.cpp").write_text("changed\n")
        self.git("commit", "-qam", "change")
        return self.git("rev-parse", "HEAD")

    def test_matching(self):
        r = parse_receipt(json.dumps(self.receipt))
        self.assertEqual(audit_receipt(self.repo, self.accepted, r, True, True),
                         {"pr": 133, "accepted_blob_count": 1, "tested_merge": "matched", "current_drift": []})

    def test_current_drift(self):
        ref = self.changed()
        self.assertEqual(audit_receipt(self.repo, ref, self.receipt)["current_drift"], ["kernel.cpp"])
        with self.assertRaisesRegex(ValueError, "current selected blob drift"):
            audit_receipt(self.repo, ref, self.receipt, require_current=True)

    def test_missing_tested(self):
        self.receipt["tested_merge_sha"] = "f" * 40
        self.assertEqual(audit_receipt(self.repo, self.accepted, self.receipt)["tested_merge"], "unavailable")
        with self.assertRaisesRegex(ValueError, "temporary tested merge unavailable"):
            audit_receipt(self.repo, self.accepted, self.receipt, require_tested=True)

    def test_tested_mismatch(self):
        self.receipt["tested_merge_sha"] = self.changed()
        with self.assertRaisesRegex(ValueError, "tested blob mismatch"):
            audit_receipt(self.repo, self.accepted, self.receipt)

    def test_accepted_mismatch(self):
        self.receipt["selected_matching_git_blob_sha1"]["kernel.cpp"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "accepted blob mismatch"):
            audit_receipt(self.repo, self.accepted, self.receipt)

    def test_missing_accepted(self):
        self.receipt["accepted_main_merge_sha"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "accepted merge unavailable"):
            audit_receipt(self.repo, self.accepted, self.receipt)

    def test_accepted_not_ancestor(self):
        self.receipt["accepted_main_merge_sha"] = self.changed()
        with self.assertRaisesRegex(ValueError, "not an ancestor"):
            audit_receipt(self.repo, self.accepted, self.receipt)

    def test_invalid_receipts(self):
        for key, value in (("schema_version", True), ("run_id", True), ("run_url", "bad"),
                           ("selected_matching_git_blob_sha1", {"../kernel.cpp": self.blob}),
                           ("platform", {"ubuntu-24.04": {"job_id": 1}, "windows-2022": {"job_id": 1}})):
            with self.subTest(key=key):
                r = copy.deepcopy(self.receipt)
                r[key] = value
                with self.assertRaises(ValueError):
                    parse_receipt(json.dumps(r))
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            parse_receipt('{"schema_version":1,"schema_version":1}')


if __name__ == "__main__":
    unittest.main()
