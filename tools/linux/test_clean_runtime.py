"""Negative controls for clean-runtime claims, without starting a native solver."""
import os
import queue
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from smoke_clean_runtime import runtime_inventory, stop


class CleanRuntimeControls(unittest.TestCase):
    def setUp(self):
        self.contexts = [
            patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=True),
            patch("smoke_clean_runtime.platform.freedesktop_os_release",
                  return_value={"ID": "ubuntu", "VERSION_ID": "24.04"}),
            patch("smoke_clean_runtime.platform.machine", return_value="x86_64"),
            patch("smoke_clean_runtime.os.geteuid", return_value=65534),
            patch("smoke_clean_runtime.shutil.which", return_value=None),
            patch("smoke_clean_runtime.subprocess.check_output", return_value="python3\t3.12\n"),
        ]
        for context in self.contexts:
            context.start()
            self.addCleanup(context.stop)

    def test_supported_runtime(self):
        self.assertEqual(runtime_inventory()["uid"], 65534)

    def test_build_tool_does_not_qualify_as_clean(self):
        with patch("smoke_clean_runtime.shutil.which", side_effect=lambda tool: "/usr/bin/gcc" if tool == "gcc" else None):
            with self.assertRaisesRegex(ValueError, "development tool"):
                runtime_inventory()

    def test_wrong_host_or_root_is_rejected(self):
        for target, value in (("platform.freedesktop_os_release", {"ID": "debian", "VERSION_ID": "13"}),
                              ("platform.machine", "aarch64"), ("os.geteuid", 0)):
            with self.subTest(target=target), patch("smoke_clean_runtime." + target, return_value=value):
                with self.assertRaises(ValueError):
                    runtime_inventory()

    def test_loader_or_python_environment_cannot_leak_from_builder(self):
        for key in ("PYTHONPATH", "EON_MULTISCALE_EXE", "LD_LIBRARY_PATH", "LD_PRELOAD"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "/builder"}):
                with self.assertRaisesRegex(ValueError, "inherited development"):
                    runtime_inventory()
        with patch.dict(os.environ, {"PATH": "/builder/bin:/usr/bin:/bin"}):
            with self.assertRaisesRegex(ValueError, "unexpected runtime PATH"):
                runtime_inventory()

    @unittest.skipUnless(sys.platform == "linux", "Linux process-group cleanup")
    def test_descendant_holding_stdout_is_reaped_before_reader_close(self):
        # Only ordinary Python children, no numerical work. The child retains
        # the pipe even after its parent receives SIGTERM.
        child = "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(60)"
        parent = ("import subprocess,sys,time; subprocess.Popen([sys.executable,'-c'," + repr(child) +
                  "]); print('ready',flush=True); time.sleep(60)")
        process = subprocess.Popen([sys.executable, "-c", parent], stdout=subprocess.PIPE,
                                   start_new_session=True)
        lines = queue.Queue()
        reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            self.assertEqual(lines.get(timeout=5), b"ready\n")
            reader.join(timeout=5)
            reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
            reader.start()
        finally:
            stop(process, reader)
        self.assertFalse(reader.is_alive())
        self.assertIsNotNone(process.poll())


if __name__ == "__main__":
    unittest.main()
