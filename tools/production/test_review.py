"""Test against original CI metadata archives, without solver execution."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from review import WINDOWS, LINUX, identity, json_value, read_archive, review, windows_review, linux_review


class TestReview(unittest.TestCase):
    def setUp(self):
        self.registry = json_value(REGISTRY.read_bytes())
        self.revisions = self.registry["source_revisions"]
        self.windows = read_archive(WIN, self.registry["windows"]["archive"], WINDOWS)
        self.linux = read_archive(LIN, self.registry["linux"]["archive"], LINUX)

    def change(self, files, name, func):
        altered = dict(files)
        obj = json_value(altered[name])
        func(obj)
        altered[name] = json.dumps(obj).encode()
        return altered

    def test_original(self):
        report = review(self.registry, WIN, LIN)
        self.assertFalse(report["release_qualified"])
        self.assertEqual(report["status"], "short_smoke_metadata_pass")

    def test_wrong_archive(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "wrong.zip"
            p.write_bytes(WIN.read_bytes() + b"extra")
            with self.assertRaisesRegex(ValueError, "artifact ZIP identity mismatch"):
                review(self.registry, p, LIN)

    def test_duplicate_member(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "duplicate.zip"
            with zipfile.ZipFile(p, "w") as z:
                for name, raw in self.linux.items():
                    z.writestr(name, raw)
                z.writestr("unexpected.txt", b"extra")
            with self.assertRaisesRegex(ValueError, "artifact member"):
                read_archive(p, identity(p.read_bytes()), LINUX)

    def test_source_mismatch(self):
        files = self.change(self.windows, "source-lock-receipt.json",
                            lambda r: r["source_revisions"].update(coupling="0" * 40))
        with self.assertRaisesRegex(ValueError, "source receipt mismatch"):
            windows_review(files, self.revisions)

    def test_windows_package_mismatch(self):
        files = self.change(self.windows, "mixed-windows-smoke.json",
                            lambda r: r["package"].update(sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "package digest mismatch"):
            windows_review(files, self.revisions)

    def test_runtime_mismatch(self):
        files = self.change(self.windows, "mixed-windows-smoke.json",
                            lambda r: r["provenance"]["runtime"].update(runner_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "runtime digest mismatch"):
            windows_review(files, self.revisions)

    def test_linux_dependency_mismatch(self):
        files = dict(self.linux, **{"build-environment.txt": b"changed"})
        with self.assertRaisesRegex(ValueError, "dependency receipt mismatch"):
            linux_review(files, self.revisions)

    def test_invalid_numeric(self):
        files = self.change(self.linux, "linux-candidate-smoke.json",
                            lambda r: r["native"].update(max_interface_residual_m3=float("nan")))
        with self.assertRaisesRegex(ValueError, "invalid interface residual"):
            linux_review(files, self.revisions)


if __name__ == "__main__":
    REGISTRY, WIN, LIN = map(Path, sys.argv[1:4])
    unittest.main(argv=[sys.argv[0]], verbosity=2)
