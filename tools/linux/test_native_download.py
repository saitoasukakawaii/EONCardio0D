"""Synthetic native evidence regressions; no numerical program executed."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile

from native_download import FILES, REPORT, verify_native_download, verify_offline_report


class NativeDownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "raw.zip"
        self.raw = {k: b"csv fixture\n" for k in FILES}
        self.manifest = {"version": 1, "domains": [], "junctions": []}
        self.complete = {"status": "completed", "accepted_steps": 2}
        for k, value in (("graph.json", {"version": 2}), ("manifest.json", self.manifest), ("complete.json", self.complete)):
            self.raw[k] = json.dumps(value).encode()
        inv = {k: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in self.raw.items()}
        self.report = {"format": "eon-native-computation-report", "schema_version": 1, "job_id": "a"*32,
                       "mode": "transient", "converged": None, "periodic_metadata": None,
                       "provenance": {key: inv[k]["sha256"] for k, key in (("graph.json", "source_graph_sha256"),
                                       ("manifest.json", "manifest_sha256"), ("complete.json", "completion_sha256"))},
                       "manifest": self.manifest, "native_completion": self.complete,
                       "retained_native_files": sorted(FILES), "native_file_inventory": inv,
                       "independent_transient_audit": {"accepted_steps": 2, "junctions": [{"max_abs_residual": 1e-14}]}}

    def make(self, embedded=None, extra=(), raw=None):
        minimal = copy.deepcopy(self.report) if embedded is None else embedded
        minimal["independent_transient_audit"] = None
        with zipfile.ZipFile(self.path, "w", compression=zipfile.ZIP_STORED) as z:
            for k, v in (self.raw if raw is None else raw).items():
                z.writestr(k, v)
            z.writestr(REPORT, json.dumps(minimal))
            for k, v in extra:
                z.writestr(k, v)

    def test_valid_report_and_offline_reopen(self):
        self.make()
        self.assertEqual(verify_native_download(self.path, self.report)["job_id"], self.report["job_id"])
        offline = dict(self.report, result_source="offline_verified_native_evidence")
        verify_offline_report(self.report, offline)

    def test_reject_other_job_duplicate_or_changed_bytes(self):
        self.make(dict(self.report, job_id="b"*32))
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            verify_native_download(self.path, self.report)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            self.make(extra=[("graph.json", self.raw["graph.json"])])
        with self.assertRaisesRegex(ValueError, "multiplicity"):
            verify_native_download(self.path, self.report)
        self.make(raw=dict(self.raw, **{"fields.csv": b"x"*len(self.raw["fields.csv"])}))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            verify_native_download(self.path, self.report)

    def test_reject_report_raw_metadata_mismatch(self):
        self.report["manifest"] = {"version": 1, "domains": [{}], "junctions": []}
        self.make()
        with self.assertRaisesRegex(ValueError, "raw manifest differs"):
            verify_native_download(self.path, self.report)

    def test_reject_offline_wrong_source_or_audit(self):
        with self.assertRaisesRegex(ValueError, "offline report identity"):
            verify_offline_report(self.report, self.report)
        offline = dict(self.report, result_source="offline_verified_native_evidence",
                       independent_transient_audit={"accepted_steps": 3, "junctions": [{"max_abs_residual": 1e-14}]})
        with self.assertRaisesRegex(ValueError, "offline independent audit"):
            verify_offline_report(self.report, offline)


if __name__ == "__main__":
    unittest.main()
