"""Synthetic ZIP fixtures: no binary or numerical solver is executed."""
import hashlib
import json
from pathlib import Path
import stat
import tempfile
import unittest
import warnings
import zipfile

from package_identity import extract_snapshot, run_bound_smoke, snapshot_package


class PackageIdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.archive = self.root / "candidate.zip"

    def make(self, extra=()):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("EONCardio0D/EONCardio0D-GUI.exe", b"fixture")
            for name, raw in extra:
                if isinstance(name, str) and "\\" in name:
                    # ZipInfo normalizes os.sep on Windows during construction.
                    # Preserve the malicious on-wire name rather than testing a
                    # harmless slash-normalized path on that platform.
                    info = zipfile.ZipInfo(name)
                    info.filename = name
                    info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, raw)
                else:
                    z.writestr(name, raw)

    def test_bound_private_snapshot_and_receipt(self):
        self.make([("EONCardio0D/gui/static/suite.html", b"gui")])
        raw = self.archive.read_bytes()
        seen = []
        def smoke(bundle):
            self.assertEqual((bundle / "EONCardio0D-GUI.exe").read_bytes(), b"fixture")
            self.assertEqual((bundle / "gui/static/suite.html").read_bytes(), b"gui")
            seen.append(bundle)
            # Mutate the original after snapshot; receipt still binds tested bytes.
            self.archive.write_bytes(b"different")
            return {"format": "eon-windows-mixed-smoke-receipt", "job_id": "fixture"}
        path = self.root / "receipt.json"
        report = run_bound_smoke(self.archive, smoke, path)
        self.assertEqual(report["schema_version"], 2)
        self.assertEqual(report["package"]["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(report["package"]["bytes"], len(raw))
        self.assertEqual(json.loads(path.read_text()), report)
        self.assertFalse(seen[0].exists())
        with self.assertRaises(ValueError):
            run_bound_smoke(self.archive, smoke, path)

    def test_unsafe_paths(self):
        for name in ("../outside", "EONCardio0D/../outside", "EONCardio0D/a\\b",
                     "EONCardio0D/C:/x", "EONCardio0D/CON.txt", "EONCardio0D/a. ",
                     "EONCardio0D/a//b", "EONCardio0D/eoncardio0d-gui.exe"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                self.make([(name, b"bad")])
                with zipfile.ZipFile(self.archive) as z:
                    self.assertEqual(z.infolist()[-1].orig_filename, name)
                with self.assertRaises(ValueError):
                    extract_snapshot(self.archive, Path(d) / "out")

    def test_aliases_duplicate_and_symlink(self):
        link = zipfile.ZipInfo("EONCardio0D/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for members in ([link], ["EONCardio0D/a", "EONCardio0D/a/x"],
                        ["EONCardio0D/A/x", "EONCardio0D/a/y"],
                        ["EONCardio0D/EONCardio0D-GUI.exe"]):
            with self.subTest(members=members), tempfile.TemporaryDirectory() as d:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    self.make([(x, b"x") for x in members])
                with self.assertRaises(ValueError):
                    extract_snapshot(self.archive, Path(d) / "out")

    def test_limits_missing_executable_and_failure_receipt(self):
        self.make([("EONCardio0D/data", b"x" * 100)])
        with self.assertRaises(ValueError):
            snapshot_package(self.archive, self.root / "copy.zip", limit=8)
        with self.assertRaises(ValueError):
            extract_snapshot(self.archive, self.root / "out", expanded_limit=5)
        with self.assertRaises(ValueError):
            extract_snapshot(self.archive, self.root / "count", member_limit=1)
        path = self.root / "failed.json"
        def fail(_):
            raise RuntimeError("smoke failed")
        with self.assertRaises(RuntimeError):
            run_bound_smoke(self.archive, fail, path)
        self.assertFalse(path.exists())
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("EONCardio0D/readme", "no executable")
        with self.assertRaises(ValueError):
            extract_snapshot(self.archive, self.root / "missing")


if __name__ == "__main__":
    unittest.main()
