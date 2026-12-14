"""Synthetic Git checkouts only: no numerical solver execution."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from verify_source_lock import PATHS, verify, check_windows_notice, git


def init(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    git(path, "config", "user.email", "test@example.invalid")
    git(path, "config", "user.name", "Source lock test")
    (path / "tracked").write_text("original", encoding="utf-8")
    git(path, "add", "tracked")
    git(path, "commit", "-qm", "baseline")
    return git(path, "rev-parse", "HEAD")


class TestSourceLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "gui"
        self.gui_sha = init(self.root)
        self.pins = {key: init(self.root / name) for key, name in PATHS.items()}
        self.lock = self.root / "lock.json"
        self.write_lock()

    def write_lock(self):
        self.lock.write_text(json.dumps({"schema_version": 1, "source_revisions": self.pins}),
                             encoding="utf-8")

    def test_exact(self):
        receipt = verify(self.root, self.lock)
        self.assertEqual(receipt["source_revisions"], dict(self.pins, gui_cardio0d=self.gui_sha))
        self.assertFalse(receipt["release_qualified"])

    def test_wrong_pin(self):
        self.pins["coupling"] = "0" * 40
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "revision mismatch"):
            verify(self.root, self.lock)

    def test_dirty(self):
        (self.root / "coupling/tracked").write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "dirty"):
            verify(self.root, self.lock)

    def test_invalid_lock(self):
        self.pins["coupling"] = "main"
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "full commit"):
            verify(self.root, self.lock)

    def test_compiler_scope(self):
        self.pins["coupled_cardio0d"] = "0" * 40
        self.write_lock()
        receipt = verify(self.root, self.lock, compiler_only=True)
        self.assertEqual(receipt["scope"], "compiler-only")
        self.assertEqual(set(receipt["source_revisions"]), {"gui_cardio0d", "coupling"})

    def test_windows_notice(self):
        receipt = verify(self.root, self.lock)
        path = self.root / "candidate.zip"
        notice = {"source_revisions": {"EONCardioCoupling": self.pins["coupling"],
                   "EONCardio0D": self.pins["coupled_cardio0d"],
                   "EONCardio1D": self.pins["coupled_cardio1d"]}}
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("app/multiscale/NOTICE.txt", json.dumps(notice) + "\nScope disclaimer")
        check_windows_notice(path, receipt)
        self.assertTrue(receipt["windows_native_notice_checked"])
        notice["source_revisions"]["EONCardioCoupling"] = "0" * 40
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("app/multiscale/NOTICE.txt", json.dumps(notice))
        with self.assertRaisesRegex(ValueError, "native pins differ"):
            check_windows_notice(path, receipt)

    def test_missing_checkout(self):
        import shutil
        shutil.rmtree(self.root / "coupling/.git")
        with self.assertRaisesRegex(ValueError, "independent checkout"):
            verify(self.root, self.lock)


if __name__ == "__main__":
    unittest.main()
