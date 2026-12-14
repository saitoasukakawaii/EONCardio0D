"""Targeted lifecycle and loopback API tests; no historical numerical solves."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import subprocess

from phase_inverse_tasks import TaskStore, Busy, digest, write_atomic
from phase_inverse_server import LocalServer
from run_job import NativeCancelled, controlled_process

JOB = b'{"schema_version":1,"backend":"native_adjoint"}'
A, B, C = "a"*32, "b"*32, "c"*32


def wait_for(store, job_id, expected):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        actual = store.status(job_id)["state"]
        if actual == expected:
            return
        time.sleep(.02)
    raise AssertionError((actual, expected))


def fake_runner(release, entered, calls, unconverged=False):
    def run(exe, source, output, timeout, cancel):
        calls.append(source.parent.name)
        output.mkdir()
        raw = source.read_bytes()
        write_atomic(output / "job.json", raw)
        entered.set()
        deadline = time.monotonic() + 10
        while not cancel.is_set() and not release.wait(.02):
            if time.monotonic() > deadline:
                raise RuntimeError("fixture release timeout")
        state = "cancelled" if cancel.is_set() else "unconverged" if unconverged else "converged"
        result = b'{"fixture":true}'
        if state != "cancelled":
            write_atomic(output / "result.json", result)
        receipt = {"schema_version": 1, "job_sha256": digest(raw),
                   "backend": "native_adjoint", "status": state,
                   "exit_code": None if state == "cancelled" else 2 if unconverged else 0,
                   "result_sha256": None if state == "cancelled" else digest(result)}
        write_atomic(output / "receipt.json", json.dumps(receipt).encode())
    return run


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"
        self.store = TaskStore(self.root, Path(sys.executable), 10)
        self.addCleanup(self.store.close)
        self.release = threading.Event()
        self.entered = threading.Event()
        self.calls = []
        self.patch = patch("phase_inverse_tasks.run_job",
                           fake_runner(self.release, self.entered, self.calls))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def start(self):
        self.store.submit(A, JOB)
        self.assertTrue(self.entered.wait(5))

    def test_identity_and_single_active(self):
        self.start()
        self.assertEqual(self.store.submit(A, JOB)["job_id"], A)
        with self.assertRaises(ValueError):
            self.store.submit(A, JOB+b" ")
        with self.assertRaises(Busy):
            self.store.submit(B, JOB)
        with self.assertRaises(Busy):
            TaskStore(self.root, Path(sys.executable))
        with self.assertRaises(ValueError):
            self.store.file(A, "result.json")
        self.release.set()
        wait_for(self.store, A, "converged")
        self.assertEqual(self.store.file(A, "result.json"), b'{"fixture":true}')
        self.assertEqual(self.store.submit(A, JOB)["state"], "converged")
        self.assertEqual(self.calls, [A])

    def test_cancel_and_no_partial_publication(self):
        self.start()
        self.assertIn(self.store.cancel(A)["state"], {"cancelling", "cancelled"})
        wait_for(self.store, A, "cancelled")
        self.assertNotIn("result.json", self.store.status(A)["files"])
        self.assertEqual(self.store.cancel(A)["state"], "cancelled")

    def test_reopen_and_corrupt_result(self):
        self.start()
        self.release.set()
        wait_for(self.store, A, "converged")
        ident = self.store.workspace_id
        self.store.close()
        with self.assertRaises(ValueError):
            self.store.submit(B, JOB)
        other = TaskStore(self.root, Path(sys.executable))
        self.addCleanup(other.close)
        self.assertEqual(other.workspace_id, ident)
        self.assertEqual(other.status(A)["state"], "converged")
        self.assertEqual(other.submit(A, JOB)["state"], "converged")
        self.assertEqual(self.calls, [A])
        (self.root / A / "run" / "result.json").write_bytes(b"changed")
        self.assertEqual(other.status(A)["state"], "invalid_receipt")
        with self.assertRaises(ValueError):
            other.file(A, "result.json")

    def test_interrupted_and_invalid_metadata(self):
        path = self.root / B
        path.mkdir()
        write_atomic(path / "submitted.json", JOB)
        write_atomic(path / "task.json", json.dumps({"schema_version":1, "job_id":B,
            "job_sha256":digest(JOB), "backend":"native_adjoint", "submitted_at":1}).encode())
        (self.root / C).mkdir()
        self.assertEqual(self.store.status(B)["state"], "interrupted")
        self.assertEqual(self.store.submit(B, JOB)["state"], "interrupted")
        self.assertEqual(self.store.status(C)["state"], "invalid_receipt")
        self.assertEqual(len(self.store.list()), 2)
        self.assertEqual(self.calls, [])
        with self.assertRaises(ValueError):
            self.store.status("../outside")


    def test_api_origin_token_and_idempotency(self):
        server = LocalServer(0, self.store)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            def call(path, data=None, headers=None):
                req = Request(server.origin+path, data=data, headers=headers or {})
                try:
                    with urlopen(req, timeout=5) as response:
                        return response.status, json.loads(response.read())
                except HTTPError as exc:
                    return exc.code, json.loads(exc.read())
            self.assertEqual(call("/api/jobs")[0], 403)
            self.assertEqual(call("/api/session", headers={"Host":"evil.test"})[0], 403)
            code, session = call("/api/session")
            self.assertEqual(code, 200)
            self.assertEqual(session["workspace_id"], self.store.workspace_id)
            auth = {"X-EON-Session":session["token"], "Origin":server.origin,
                    "Content-Type":"application/json"}
            self.assertEqual(call("/api/jobs/"+A, JOB, {**auth,"Origin":"https://evil.test"})[0], 403)
            self.assertEqual(call("/api/jobs/"+A, JOB, {"Origin":server.origin})[0], 403)
            self.assertEqual(call("/api/jobs/"+A, JOB, auth)[0], 200)
            self.assertTrue(self.entered.wait(5))
            self.assertEqual(call("/api/jobs/"+A, JOB, auth)[0], 200)
            self.assertEqual(call("/api/jobs/"+A, JOB+b" ", auth)[0], 400)
            self.assertEqual(call("/api/jobs/"+B, JOB, auth)[0], 409)
            self.assertEqual(call("/api/jobs/"+A+"/cancel", b"", auth)[0], 200)
            wait_for(self.store, A, "cancelled")
            self.assertEqual(call("/api/jobs/"+A, headers=auth)[1]["state"], "cancelled")
            self.assertEqual(call("/api/jobs/"+A+"/files/result.json", headers=auth)[0], 400)
            self.assertEqual(call("/api/jobs/"+A+"/files/receipt.json", headers=auth)[0], 200)
            self.assertEqual(self.calls, [A])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


class ChildTests(unittest.TestCase):
    def run_child(self, code, timeout, event=None, limit=4096):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            return controlled_process([sys.executable, "-c", code], root,
                                      root/"out", root/"err", timeout, event, stdout_limit=limit)

    def test_real_child_exit(self):
        self.assertEqual(self.run_child("raise SystemExit(2)", 5), 2)

    def test_real_child_cancel(self):
        event = threading.Event()
        timer = threading.Timer(.25, event.set)
        timer.start()
        try:
            with self.assertRaises(NativeCancelled):
                self.run_child("import time; time.sleep(20)", 5, event)
        finally:
            timer.cancel()
            timer.join()

    def test_real_child_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_child("import time; time.sleep(20)", .2)

    def test_real_child_output_cap(self):
        with self.assertRaisesRegex(ValueError, "output exceeds"):
            self.run_child("print('x'*10000, flush=True)", 5, limit=1024)


if __name__ == "__main__":
    unittest.main()
