"""Fault-injection tests of GUI process budgets; no numerical case is run."""
import errno
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import BoundedSemaphore, Thread
import unittest
from unittest.mock import patch

import native_process as native
import server as bridge
from multiscale_bridge import Jobs


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="eon budget 中文 ")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_code(self, code, **kwargs):
        return native.run_bounded([sys.executable, "-I", "-c", code],
                                  cwd=self.root, **kwargs)

    def test_exact_streams_and_nonconvergence_exit_are_preserved(self):
        result = self.run_code("import sys; sys.stdout.buffer.write(b'{\\\"converged\\\":false}\\n'); "
                               "sys.stderr.buffer.write(b'notice\\n'); sys.exit(2)")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'{"converged":false}\n')
        self.assertEqual(result.stderr, b'notice\n')

    def test_each_console_stream_is_bounded_even_on_fast_exit(self):
        for stream in ("stdout", "stderr"):
            with self.subTest(stream=stream):
                with self.assertRaisesRegex(RuntimeError, stream + " exceeds"):
                    self.run_code("import sys; sys." + stream + ".buffer.write(b'x'*65536)",
                                  console_limit=1024)

    def test_output_byte_limit_is_checked_before_launch_and_after_exit(self):
        with self.assertRaisesRegex(RuntimeError, "file byte budget"):
            self.run_code("from pathlib import Path; Path('result').write_bytes(b'x'*8192)",
                          output_limit=1024)
        with patch.object(native.subprocess, "Popen") as launch:
            with self.assertRaisesRegex(RuntimeError, "file byte budget"):
                self.run_code("pass", output_limit=1024)
            launch.assert_not_called()

    def test_running_writer_is_stopped_and_child_reaped(self):
        launch = native.subprocess.Popen
        children = []
        def record(*args, **kwargs):
            child = launch(*args, **kwargs)
            children.append(child)
            return child
        with patch.object(native.subprocess, "Popen", side_effect=record):
            with self.assertRaisesRegex(RuntimeError, "stdout exceeds"):
                self.run_code("import sys,time; sys.stdout.buffer.write(b'x'*8192); "
                              "sys.stdout.flush(); time.sleep(20)", console_limit=1024)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())
        self.assertEqual(self.run_code("import sys; sys.stdout.buffer.write(b'recovered\\n')").stdout, b'recovered\n')

    def test_timeout_reaps_child_and_next_call_is_usable(self):
        launch = native.subprocess.Popen
        children = []
        def record(*args, **kwargs):
            child = launch(*args, **kwargs)
            children.append(child)
            return child
        with patch.object(native.subprocess, "Popen", side_effect=record):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.run_code("import time; time.sleep(20)", timeout=0.15)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())
        self.assertEqual(self.run_code("import sys; sys.stdout.buffer.write(b'ready\\n')").stdout, b'ready\n')

    def test_launch_failure_propagates_without_publishing_output(self):
        with self.assertRaises(OSError):
            native.run_bounded([self.root / "missing-executable"], cwd=self.root)
        self.assertEqual(self.run_code("print('ready')").returncode, 0)

    def test_entry_count_bounds_traversal(self):
        for i in range(5):
            (self.root / str(i)).mkdir()
        with self.assertRaisesRegex(RuntimeError, "too many files or directories"):
            native.check_output_budget(self.root, 1024, max_entries=4)

    @unittest.skipIf(os.name == "nt", "Creating symlinks requires Windows privilege")
    def test_output_links_and_special_files_are_rejected(self):
        (self.root / "linked").symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "link or nonregular"):
            native.check_output_budget(self.root, 1024)
        (self.root / "linked").unlink()
        os.mkfifo(self.root / "pipe")
        with self.assertRaisesRegex(RuntimeError, "link or nonregular"):
            native.check_output_budget(self.root, 1024)


class ServiceRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = bridge.ModelServer(0, sys.executable, transient=sys.executable)
        cls.worker = Thread(target=cls.service.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.service.shutdown()
        cls.worker.join()
        cls.service.server_close()

    def test_faults_leave_existing_results_and_release_shared_slot(self):
        model = {"hr":60,"modules":[{"type":"Pressure","name":"S","P":10},
                 {"type":"C","name":"A","C":2,"Vinit":1},
                 {"type":"R","name":"feed","from":"S","to":"A","R":3}]}
        transient = {"schema_version":1,"backend":"hybrid_bdf","duration_s":1,
                     "sample_hz":8,"controls":{},"model":model}
        before = {"/api/results/previous.csv":b"previous accepted bytes"}
        self.service.results = dict(before)
        faults = ((subprocess.TimeoutExpired("fixture",90),504),
                  (RuntimeError("Native stdout exceeds the console byte budget"),500),
                  (OSError(errno.ENOSPC,"No space left on device"),500),
                  (FileNotFoundError("Native executable disappeared"),500))
        for path, payload in (("/api/run", {"config":model}),
                              ("/api/transient/run", {"case":transient})):
            for error, expected in faults:
                with self.subTest(path=path,error=type(error).__name__):
                    with patch.object(bridge.transient_bridge.native_process,
                                      "run_bounded", side_effect=error) as launch:
                        connection = HTTPConnection(*self.service.server_address, timeout=5)
                        try:
                            connection.request("POST",path,json.dumps(payload),
                                               {"Content-Type":"application/json"})
                            response = connection.getresponse()
                            self.assertEqual(response.status,expected)
                            self.assertTrue(json.loads(response.read())["error"])
                        finally:
                            connection.close()
                        launch.assert_called_once()
                    self.assertEqual(self.service.results,before)
                    self.assertTrue(self.service.slot.acquire(blocking=False))
                    self.service.slot.release()

    def test_mixed_startup_failure_rolls_back_receipt_and_slot(self):
        slot = BoundedSemaphore(1)
        jobs = Jobs(slot)
        self.addCleanup(jobs.close)
        raw = '{"version":2}'
        import hashlib
        request = {"service_id":jobs.service_id,"job_id":"5"*32,
                   "graph_json":raw,"graph_sha256":hashlib.sha256(raw.encode()).hexdigest()}
        with patch.object(Jobs,"available",True), patch.object(Thread,"start",side_effect=RuntimeError("thread unavailable")):
            with self.assertRaisesRegex(RuntimeError,"thread unavailable"):
                jobs.submit(campaign=request)
        self.assertEqual(jobs.jobs,{})
        self.assertEqual(jobs.campaign_receipts,{})
        self.assertTrue(slot.acquire(blocking=False))
        slot.release()
        # A synchronous allocation failure is also rejected before acceptance.
        with patch.object(Jobs,"available",True), patch("multiscale_bridge.tempfile.mkdtemp",side_effect=OSError(errno.ENOSPC,"disk full")):
            with self.assertRaises(OSError):
                jobs.submit(campaign=request)
        self.assertEqual(jobs.jobs,{})
        self.assertEqual(jobs.campaign_receipts,{})
        self.assertTrue(slot.acquire(blocking=False))
        slot.release()


if __name__ == "__main__":
    unittest.main()
