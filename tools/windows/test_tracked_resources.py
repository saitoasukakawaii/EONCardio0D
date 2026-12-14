"""Execute the real CMake staging guard against isolated Git fixtures."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HELPER = Path(__file__).with_name("TrackedResources.cmake").resolve()
CMAKE = os.environ.get("EON_TEST_CMAKE") or shutil.which("cmake")


class TrackedResources(unittest.TestCase):
    def setUp(self):
        if not CMAKE:
            self.fail("CMake is required; set EON_TEST_CMAKE to its absolute path")
        self.tmp = tempfile.TemporaryDirectory(prefix="eon tracked resources ")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.app = self.root / "package"
        self.git("init", "-q")
        (self.source / "examples/nested").mkdir(parents=True)
        (self.source / "gui/static").mkdir(parents=True)
        (self.source / "examples/nested/公开 model.yaml").write_bytes(b"model: tracked\n")
        (self.source / "gui/static/index.html").write_bytes(b"tracked page\n")
        (self.source / ".gitignore").write_text("examples/private*.json\n", encoding="utf-8")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.source), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def stage(self):
        script = self.root / "stage.cmake"
        script.write_text(
            'cmake_minimum_required(VERSION 3.16)\n'
            'set(SOURCE "' + self.source.as_posix() + '")\n'
            'set(APP "' + self.app.as_posix() + '")\n'
            'include("' + HELPER.as_posix() + '")\n'
            'eon_stage_tree("examples" "${APP}/examples" "*.yaml" "*.json")\n'
            'eon_stage_tree("gui/static" "${APP}/gui/static")\n'
            'eon_finish_resources()\n', encoding="utf-8")
        return subprocess.run([CMAKE, "-P", str(script)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def rejects(self, message):
        result = self.stage()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stdout)

    def test_tracked_bytes_and_nested_unicode_names_are_preserved(self):
        # This local note is outside the selected source extensions.
        (self.source / "examples/local-note.txt").write_bytes(b"do not package")
        result = self.stage()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((self.app / "examples/nested/公开 model.yaml").read_bytes(), b"model: tracked\n")
        self.assertEqual((self.app / "gui/static/index.html").read_bytes(), b"tracked page\n")
        self.assertFalse((self.app / "examples/local-note.txt").exists())
        # Repeated clean staging is valid and still uses the exact same inputs.
        result = self.stage()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_untracked_model_is_refused_and_preserved(self):
        data = self.source / "examples/private-patient.yaml"
        data.write_bytes(b"private input")
        self.rejects("untracked or ignored")
        self.assertEqual(data.read_bytes(), b"private input")
        self.assertFalse((self.app / "examples/private-patient.yaml").exists())

    def test_ignored_model_is_also_refused_and_preserved(self):
        data = self.source / "examples/private-patient.json"
        data.write_bytes(b"private input")
        self.git("check-ignore", str(data))
        self.rejects("untracked or ignored")
        self.assertEqual(data.read_bytes(), b"private input")
        self.assertFalse((self.app / "examples/private-patient.json").exists())

    def test_untracked_static_asset_cannot_enter_bundle(self):
        data = self.source / "gui/static/local-patient.txt"
        data.write_bytes(b"private input")
        self.rejects("untracked or ignored")
        self.assertFalse((self.app / "gui/static/local-patient.txt").exists())
        self.assertTrue(data.exists())

    def test_modified_tracked_model_is_refused(self):
        (self.source / "examples/nested/公开 model.yaml").write_bytes(b"different model\n")
        self.rejects("differs from the recorded commit")

    def test_staged_but_uncommitted_model_is_refused(self):
        data = self.source / "examples/new.yaml"
        data.write_bytes(b"new model\n")
        self.git("add", str(data))
        self.rejects("differs from the recorded commit")

    def test_stale_package_data_is_refused_without_deletion(self):
        data = self.app / "examples/local-patient.yaml"
        data.parent.mkdir(parents=True)
        data.write_bytes(b"keep this local material")
        self.rejects("unexpected resource")
        self.assertEqual(data.read_bytes(), b"keep this local material")

    @unittest.skipIf(os.name == "nt", "Creating symlinks requires Windows privilege")
    def test_source_and_destination_links_are_refused(self):
        link = self.source / "examples/linked.yaml"
        link.symlink_to(self.source / "examples/nested/公开 model.yaml")
        self.rejects("contains a link")
        link.unlink()
        (self.app / "examples").mkdir(parents=True)
        (self.app / "examples/linked.yaml").symlink_to(self.source / "examples/nested/公开 model.yaml")
        self.rejects("contains a link")

    @unittest.skipIf(os.name == "nt", "Creating symlinks requires Windows privilege")
    def test_destination_directory_link_is_refused_before_writing(self):
        outside = self.root / "keep-outside"
        outside.mkdir()
        self.app.mkdir()
        (self.app / "examples").symlink_to(outside, target_is_directory=True)
        self.rejects("contains a link")
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
