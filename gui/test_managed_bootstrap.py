"""06N managed bootstrap lifecycle, plus optional real native integration."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

from phase_inverse_server import LocalServer
from phase_inverse_tasks import TaskStore
from run_job import check_bootstrap, NativeCancelled, bootstrap_options

A, B, C = ("a"*32, "b"*32, "c"*32)
OPTS = dict(sigma=.02, count=100, seed=61012, workers=4)
RAW = b'{"schema_version":1,"variables":[{}],"observations":[{"role":"training"}]}'


class Managed(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = TaskStore(Path(temp.name)/"jobs", Path(sys.executable))
        self.addCleanup(self.store.close)

    def test_controls(self):
        for key, bad in [("seed", True), ("workers", 0), ("count", 99), ("seed", -1),
                         ("workers", 17), ("sigma", float("nan")), ("count", 2001)]:
            with self.assertRaises(ValueError):
                bootstrap_options({**OPTS, key: bad})
        with self.assertRaises(ValueError):
            bootstrap_options(dict(OPTS, directory="x"))
        with self.assertRaises(ValueError):
            self.store.submit(A, RAW.replace(b'"variables"', b'"backend":"eonopt_matrix_free_trust","variables"'), OPTS)

    def test_incomplete_report(self):
        report = dict(converged=True, bootstrap=dict(method="parametric_percentile_z",
                      requested=100, seed=61012, sigma=.02, samples=[], intervals=None,
                      status="refit_failed"))
        check_bootstrap(report, OPTS, 2)
        with self.assertRaises(ValueError):
            check_bootstrap(report, OPTS, 0)
        report["bootstrap"]["seed"] = 1
        with self.assertRaises(ValueError):
            check_bootstrap(report, OPTS, 2)

    def test_loopback_cancel_resume(self):
        entered = threading.Event()
        calls = []

        def process(command, cwd, stdout, stderr, timeout, cancel, **kwargs):
            if command[1] == "--capabilities":
                stdout.write_text('{"schema_version":1,"backends":{"native_adjoint":true}}')
                return 0
            calls.append(command)
            cache = cwd.parent/"blocks"
            if len(calls) == 1:
                cache.mkdir()
                (cache/"bootstrap-0.block").write_bytes(b"first")
                (cache/"bootstrap-16.block.part-orphan").mkdir()
                stderr.write_text("bootstrap 16/100 computed\nbootstrap 80/100 computed\n")
                entered.set()
                if cancel.wait(5):
                    raise NativeCancelled("cancelled")
                raise ValueError("fixture timed out")
            if (cache/"bootstrap-0.block").read_bytes() != b"first" or len(list(cache.iterdir())) != 1:
                raise ValueError("wrong restored blocks")
            stderr.write_text("bootstrap 16/100 restored\n"+"".join(
                f"bootstrap {k}/100 computed\n" for k in [32, 48, 64, 80, 96, 100]))
            stdout.write_text(json.dumps(dict(schema_version=1, backend="native_adjoint",
                              status="converged", converged=True,
                              bootstrap=dict(status="complete", samples=[[0]]*100, intervals=[{}],
                                             seed=61012, requested=100, sigma=.02,
                                             method="parametric_percentile_z"))))
            return 0

        with patch("run_job.controlled_process", process), LocalServer(0, self.store) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(path, raw=b"", **headers):
                    auth = {"X-EON-Session": server.token, "Origin": server.origin,
                            "Content-Type": "application/json", **headers}
                    with urlopen(Request(server.origin+"/api/jobs/"+path, raw, auth), timeout=5) as r:
                        return json.load(r)

                post(A+"/bootstrap", RAW, **{"X-EON-Bootstrap": json.dumps(OPTS)})
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.store.status(A)["progress"]["completed"], 16)
                with self.assertRaises(ValueError):
                    self.store.submit(A, RAW, dict(OPTS, seed=1))
                post(A+"/cancel")
                self.store.thread.join(3)
                self.assertEqual(self.store.status(A)["state"], "cancelled")
                self.assertNotIn("result.json", self.store.status(A)["files"])
                body = json.dumps(dict(parent=A, workers=2)).encode()
                post(B+"/resume", body)
                self.store.thread.join(3)
                snap = post(B+"/resume", body)
                self.assertEqual(snap["state"], "converged")
                self.assertEqual(snap["progress"], dict(completed=100, restored=16, total=100))
                self.assertEqual(snap["parent"], A)
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[1][3:], ["0.02", "100", "61012", "2", "../blocks"])
                self.assertEqual(self.store.status(A)["state"], "cancelled")
                (self.store.root/A/"submitted.json").write_bytes(RAW+b" ")
                with self.assertRaises(ValueError):
                    self.store.resume(C, A, 2)
            finally:
                server.shutdown()
                thread.join(3)

    def test_sparse_recovery(self):
        with patch("phase_inverse_tasks.run_job") as native:
            self.store.submit(A, RAW, OPTS)
            self.store.thread.join(3)
            cache = self.store.root/A/"blocks"
            cache.mkdir()
            (cache/"bootstrap-0.block.part-orphan").mkdir()
            (cache/"bootstrap-112.block").write_bytes(b"outside")
            self.assertFalse(self.store.status(A)["checkpointed"])
            with self.assertRaises(ValueError):
                self.store.resume(B, A, 2)
            expected = {"bootstrap-16.block": b"middle", "bootstrap-96.block": b"tail"}
            for name, data in expected.items():
                (cache/name).write_bytes(data)
            self.assertEqual(self.store.status(A)["checkpoint_samples"], 20)
            self.store.resume(B, A, 2)
            self.store.thread.join(3)
            copied = self.store.root/B/"blocks"
            self.assertEqual({f.name: f.read_bytes() for f in copied.iterdir()}, expected)
            self.assertFalse((cache/"bootstrap-0.block").exists())
            bad = cache/"bootstrap-64.block"
            for data in (b"", b"x"*32769):
                bad.write_bytes(data)
                self.assertTrue(self.store.status(A)["checkpoint_error"])
                self.assertFalse(self.store.status(A)["checkpointed"])
                with self.assertRaises(ValueError):
                    self.store.resume(C, A, 2)
                self.assertFalse((self.store.root/C).exists())
            self.assertEqual(native.call_count, 2)

    @unittest.skipUnless(os.getenv("EON_BOOTSTRAP_EXE"), "requires native CLI")
    def test_real_resume(self):
        raw = Path(os.environ["EON_BOOTSTRAP_JOB"]).read_bytes()
        self.store.exe = Path(os.environ["EON_BOOTSTRAP_EXE"]).resolve(strict=True)
        self.store.submit(A, raw, OPTS)
        self.store.thread.join(30)
        original = self.store.file(A, "result.json")
        # Simulate loss of the final receipt and first and one interior block.
        path = self.store.root/A
        (path/"run/receipt.json").unlink()
        for k in (0, 48):
            (path/f"blocks/bootstrap-{k}.block").unlink()
        self.assertEqual(self.store.status(A)["state"], "interrupted")
        self.store.resume(B, A, 2)
        self.store.thread.join(30)
        self.assertEqual(self.store.status(B)["progress"]["restored"], 68)
        self.assertEqual(self.store.file(B, "result.json"), original)


if __name__ == "__main__":
    unittest.main()
