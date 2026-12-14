"""Synthetic PE-name/manifest regressions; never execute fixture binaries."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import stage_native_candidate as stage


class DependencyTests(unittest.TestCase):
    def test_objdump_parser_keeps_literal_plus_and_empty_import(self):
        result = SimpleNamespace(stdout=(
            "file format pei-x86-64\n"
            "\tDLL Name: KERNEL32.dll \r\n"
            "\tDLL Name: libstdc++-6.dll\n"
            "\tDLL Name:\n"
            "\tDLL Name: libgcc_s_seh-1.dll\n"))
        with patch.object(stage.subprocess, "run", return_value=result):
            self.assertEqual(stage.imports(Path("fixture.exe"), Path("objdump")),
                             ["KERNEL32.dll", "libstdc++-6.dll", "", "libgcc_s_seh-1.dll"])

    def test_non_pe_rejected(self):
        with patch.object(stage.subprocess, "run",
                          return_value=SimpleNamespace(stdout="file format elf64-x86-64")):
            with self.assertRaisesRegex(RuntimeError, "Not a Windows x64 PE"):
                stage.imports(Path("fixture.exe"), Path("objdump"))

    def test_recursive_plus_runtime_and_system_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root/"prefix"; prefix.mkdir()
            system = root/"system"; system.mkdir()
            runner = root/"native.exe"; runner.touch()
            for name in ("libstdc++-6.dll", "libgcc_s_seh-1.dll"):
                (prefix/name).touch()
            (system/"kernel32.dll").touch()
            graph = {
                runner.name: ["LIBSTDC++-6.DLL", "KERNEL32.dll"],
                "libstdc++-6.dll": ["libgcc_s_seh-1.dll", "api-ms-win-core-file-l1-2-0.dll"],
                "libgcc_s_seh-1.dll": ["libstdc++-6.dll"],
            }
            with patch.object(stage, "imports", side_effect=lambda p, _: graph[p.name]):
                found, system_imports = stage.dependency_closure(runner, prefix, system, Path("objdump"))
            self.assertEqual([p.name for p in found], ["libgcc_s_seh-1.dll", "libstdc++-6.dll"])
            self.assertEqual(system_imports, ["api-ms-win-core-file-l1-2-0.dll", "kernel32.dll"])

    def test_unsafe_or_missing_import_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root/"prefix"; prefix.mkdir()
            system = root/"system"; system.mkdir()
            runner = root/"native.exe"; runner.touch()
            for name in ("../escape.dll", r"C:\bad.dll", "a/b.dll", "a b.dll",
                         "a:stream.dll", ".hidden.dll", "a.exe", "", "a\0.dll"):
                with self.subTest(name=name), patch.object(stage, "imports", return_value=[name]):
                    with self.assertRaisesRegex(RuntimeError, "Invalid PE import name.*native.exe"):
                        stage.dependency_closure(runner, prefix, system, Path("objdump"))
            with patch.object(stage, "imports", return_value=["missing++.dll"]):
                with self.assertRaisesRegex(RuntimeError, "Unresolved non-system PE import"):
                    stage.dependency_closure(runner, prefix, system, Path("objdump"))


class ManifestTests(unittest.TestCase):
    def test_cmake_stages_plus_runtime_and_rejects_tampering(self):
        cmake = shutil.which("cmake")
        self.assertIsNotNone(cmake, "CMake is required for the manifest regression")
        script = Path(__file__).resolve().parents[2]/"cmake"/"StageWindowsMultiscale.cmake"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = root/"payload"; payload.mkdir()
            app = root/"app"
            names = ["eon-multiscale.exe", "multiscale_graph.py", "NOTICE.txt", "libstdc++-6.dll"]
            for name in names:
                (payload/name).write_bytes(("fixture:"+name).encode())
            manifest = "".join(hashlib.sha256((payload/n).read_bytes()).hexdigest()+"  "+n+"\n"
                               for n in names)
            (payload/"SHA256SUMS").write_text(manifest, encoding="ascii")
            args = [cmake, f"-DAPP={app}", f"-DPAYLOAD={payload}", "-P", str(script)]
            proc = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((app/"multiscale"/"libstdc++-6.dll").read_bytes(),
                             (payload/"libstdc++-6.dll").read_bytes())
            (payload/"libstdc++-6.dll").write_bytes(b"tampered")
            proc = subprocess.run(args, capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("SHA-256 mismatch", proc.stderr)
            (payload/"libstdc++-6.dll").write_bytes(b"fixture:libstdc++-6.dll")
            (payload/"SHA256SUMS").write_text(manifest+"0"*64+"  ../escape.dll\n", encoding="ascii")
            proc = subprocess.run(args, capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Invalid SHA256SUMS entry", proc.stderr)


if __name__ == "__main__":
    unittest.main()
