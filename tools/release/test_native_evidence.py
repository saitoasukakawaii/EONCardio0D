"""Evidence/source/package negative controls; no native program is executed."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import warnings
import zipfile

from native_evidence import (BASE_FILES, candidate_snapshot, encode, identity, parse,
                             retain, verify)
from native_download import FILES, REPORT


class NativeEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.lock = self.work / "source-lock.json"
        self.pins = {name: char * 40 for name, char in zip(
            ("gui_cardio0d", "coupling", "coupled_cardio0d", "coupled_cardio1d"), "abcd")}
        self.lock.write_bytes(encode({"schema_version": 1, "scope": "native-candidate",
                                     "release_qualified": False, "source_revisions": self.pins}))
        self.package = {"sha256": "e" * 64, "bytes": 1024}
        self.native = self.work / "original-native.zip"
        self.output = self.work / "retained"
        self.host_python = self.work / "host-python"
        self.host_python.write_bytes(b"synthetic external interpreter")
        self.root = self.work / "candidate"
        self.root.mkdir()
        self.make_candidate()
        self.make_native()

    def make_candidate(self, windows=False):
        shutil.rmtree(self.root)
        self.root.mkdir()
        for name, raw in (("multiscale/multiscale_graph.py", b"synthetic compiler"),
                          ("multiscale/eon-multiscale" + (".exe" if windows else ""), b"synthetic runner")):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if windows:
            (self.root / "runtime").mkdir()
            (self.root / "runtime/python.exe").write_bytes(b"synthetic private interpreter")
            (self.root / "EONCardio0D-GUI.exe").write_bytes(b"synthetic launcher")
            notice = {"source_revisions": {"EONCardioCoupling": self.pins["coupling"],
                      "EONCardio0D": self.pins["coupled_cardio0d"], "EONCardio1D": self.pins["coupled_cardio1d"]}}
            (self.root / "multiscale/NOTICE.txt").write_bytes(encode(notice) + b"Not a redistribution approval.\n")
        else:
            files = {p.relative_to(self.root).as_posix(): identity(p) for p in self.root.rglob("*") if p.is_file()}
            manifest = {"schema": "eon-linux-candidate.v1", "platform": "linux-x86_64-ubuntu-24.04",
                        "source_revisions": self.pins, "files": files,
                        "redistribution": "not_reviewed_no_binary_publication"}
            (self.root / "candidate-manifest.json").write_bytes(encode(manifest))
        self.platform = "windows-x64" if windows else "linux-x86_64-ubuntu-24.04"
        self.candidate = candidate_snapshot(self.root, self.lock, self.platform, self.host_python)

    def make_native(self, report=None, raw=None, extra=()):
        if report is None:
            self.raw = {name: b"synthetic,csv\n1,2\n" for name in FILES}
            self.manifest = {"version": 1, "domains": [], "junctions": []}
            self.complete = {"status": "completed", "accepted_steps": 2}
            for name, value in (("graph.json", {"version": 2}), ("manifest.json", self.manifest),
                                ("complete.json", self.complete)):
                self.raw[name] = encode(value)
            inv = {name: {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                   for name, value in self.raw.items()}
            self.report = {"format": "eon-native-computation-report", "schema_version": 1,
                           "job_id": "a" * 32, "mode": "transient", "converged": None,
                           "periodic_metadata": None, "manifest": self.manifest, "native_completion": self.complete,
                           "retained_native_files": sorted(FILES), "native_file_inventory": inv,
                           "independent_transient_audit": None,
                           "provenance": {key: inv[name]["sha256"] for name, key in (
                               ("graph.json", "source_graph_sha256"), ("manifest.json", "manifest_sha256"),
                               ("complete.json", "completion_sha256"))}}
            self.report["provenance"]["runtime"] = {key: value["sha256"]
                                                    for key, value in self.candidate["inventory"]["runtime"].items()}
            report = self.report
        with zipfile.ZipFile(self.native, "w", compression=zipfile.ZIP_STORED) as z:
            for name, value in (self.raw if raw is None else raw).items():
                z.writestr(name, value)
            z.writestr(REPORT, encode(report))
            for name, value in extra:
                z.writestr(name, value)

    def browser_reports(self):
        browser = dict(self.report, independent_transient_audit={
            "accepted_steps": 2, "junctions": [{"max_abs_residual": 1e-14}]})
        offline = dict(browser, result_source="offline_verified_native_evidence")
        return encode(browser), encode(offline)

    def keep(self, **kwargs):
        return retain(self.output, self.native, self.candidate, self.package, **kwargs)

    def test_linux_byte_exact_evidence_and_external_smoke_binding(self):
        browser, offline = self.browser_reports()
        summary = self.keep(browser_report=browser, offline_report=offline)
        self.assertEqual((self.output / "native-evidence.zip").read_bytes(), self.native.read_bytes())
        self.assertEqual((self.output / "manifest.json").read_bytes(), self.raw["manifest.json"])
        self.assertEqual((self.output / "native-report.json").read_bytes(), encode(self.report))
        self.assertEqual((self.output / "browser-report.json").read_bytes(), browser)
        binding = verify(self.output)
        self.assertFalse(binding["release_qualified"])
        self.assertEqual(set(binding["files"]), BASE_FILES | {"candidate-manifest.json", "browser-report.json", "offline-report.json"})
        smoke = {"package": self.package, "source_revisions": self.pins, "native_evidence": summary,
                 "native": {"job_id": self.report["job_id"], "provenance": self.report["provenance"], "accepted_steps": 2}}
        receipt = self.work / "smoke.json"
        receipt.write_bytes(encode(smoke))
        verify(self.output, receipt)
        smoke["package"] = dict(self.package, sha256="f" * 64)
        receipt.write_bytes(encode(smoke))
        with self.assertRaisesRegex(ValueError, "smoke/evidence binding"):
            verify(self.output, receipt)

    def test_windows_private_package_binding_without_executable_retention(self):
        self.make_candidate(windows=True)
        self.make_native()
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))
        import smoke_multiscale
        package = self.work / "windows.zip"
        with zipfile.ZipFile(package, "w") as z:
            for path in self.root.rglob("*"):
                if path.is_file():
                    z.write(path, "EONCardio0D/" + path.relative_to(self.root).as_posix())
        expected = identity(package)
        def fake_smoke(bundle, *, capture, source_lock_receipt):
            capture["candidate"] = candidate_snapshot(bundle, source_lock_receipt, "windows-x64")
            capture["native_path"] = self.native
            # Replacing the public path after extraction cannot relabel the tested package.
            package.write_bytes(b"replaced after private snapshot")
            return {"format": "eon-windows-mixed-smoke-receipt", "job_id": self.report["job_id"],
                    "provenance": self.report["provenance"], "accepted_steps": 2}
        receipt = self.work / "windows-smoke.json"
        with mock.patch.object(smoke_multiscale, "smoke", fake_smoke):
            result = smoke_multiscale.run_package(package, receipt, self.output, self.lock)
        self.assertEqual({k: result["package"][k] for k in expected}, expected)
        verify(self.output, receipt)
        self.assertEqual(set(verify(self.output)["files"]), BASE_FILES | {"candidate-notice.txt"})
        self.assertFalse(any(p.suffix.lower() in {"exe", ".exe", ".dll", ".py"} for p in self.output.iterdir()))

    def test_reject_source_pins_release_claim_and_dirty_manifest(self):
        original = self.lock.read_bytes()
        for change in ({"source_revisions": dict(self.pins, coupling="f" * 40)}, {"release_qualified": True}):
            with self.subTest(change=change):
                self.lock.write_bytes(encode(dict(parse(original), **change)))
                with self.assertRaises(ValueError):
                    candidate_snapshot(self.root, self.lock, self.platform, self.host_python)
        self.lock.write_bytes(original)
        (self.root / "multiscale/eon-multiscale").write_bytes(b"different candidate runner")
        with self.assertRaisesRegex(ValueError, "Linux candidate manifest mismatch"):
            candidate_snapshot(self.root, self.lock, self.platform, self.host_python)

    def test_reject_runtime_from_another_candidate(self):
        report = copy.deepcopy(self.report)
        report["provenance"]["runtime"]["runner_sha256"] = "f" * 64
        self.make_native(report=report)
        with self.assertRaisesRegex(ValueError, "runtime differs"):
            self.keep()
        self.assertFalse(self.output.exists())

    def test_reject_native_modification_duplicates_and_binary_attachment(self):
        for raw, extra in ((dict(self.raw, **{"fields.csv": b"corrupt"}), ()),
                           (None, [("graph.json", self.raw["graph.json"])]),
                           (None, [("candidate.exe", b"unapproved binary")])):
            with self.subTest(extra=extra), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                self.make_native(report=self.report, raw=raw, extra=extra)
                with self.assertRaises(ValueError):
                    self.keep()
                self.assertFalse(self.output.exists())

    def test_reject_other_browser_job_and_changed_offline_audit(self):
        browser, offline = self.browser_reports()
        wrong_job = encode(dict(parse(browser), job_id="b" * 32))
        wrong_audit = encode(dict(parse(offline), independent_transient_audit={"accepted_steps": 999}))
        for a, b in ((wrong_job, offline), (browser, wrong_audit), (browser, None)):
            with self.subTest():
                with self.assertRaises(ValueError):
                    self.keep(browser_report=a, offline_report=b)
                self.assertFalse(self.output.exists())

    def test_reject_modified_retained_bytes_extra_file_or_package_label(self):
        self.keep()
        path = self.output / "manifest.json"
        original = path.read_bytes()
        path.write_bytes(b"x" * len(original))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            verify(self.output)
        path.write_bytes(original)
        extra = self.output / "unapproved.exe"
        extra.write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "file set"):
            verify(self.output)
        extra.unlink()
        binding = parse((self.output / "binding.json").read_bytes())
        binding["package"]["sha256"] = "f" * 64
        (self.output / "binding.json").write_bytes(encode(binding))
        with self.assertRaisesRegex(ValueError, "candidate/package/source"):
            verify(self.output)

    def test_reject_existing_destination_and_oversize_before_publish(self):
        self.output.mkdir()
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.keep()
        self.assertEqual(list(self.output.iterdir()), [])
        self.output.rmdir()
        with mock.patch("native_evidence.ZIP_LIMIT", 16):
            with self.assertRaisesRegex(ValueError, "byte budget"):
                self.keep()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
