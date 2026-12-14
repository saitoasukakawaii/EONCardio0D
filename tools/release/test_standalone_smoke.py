"""Synthetic HTTP transport and evidence controls; no numerical solver runs."""
from contextlib import contextmanager
import csv
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest import mock

import standalone_smoke as smoke


def csv_bytes(names, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(names)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


class StandaloneSmokeTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.output = self.work / "capture"
        self.requests = []
        zero_url = "/api/results/" + "a" * 32 + ".csv"
        wave_url = "/api/results/" + "b" * 32 + "-waveform.csv"
        event_url = "/api/results/" + "b" * 32 + "-events.csv"
        names = ["phase_s", "P_In0", "P_Distal0", "V_In0", "V_Distal0", "Q_branch0_seg0"]
        rows = [[(i + 1) / 8, 1500., 1000., 0., 0., 5.] for i in range(8)]
        self.zero = {"summary": {"converged": True, "integrator": "backward_euler", "cycles": 2,
                     "required_stable_cycles": 1, "stable_cycles": 1, "dt_s": .125, "volume_max_drift_ml": 0.},
                     "series": {name: [row[j] for row in rows] for j, name in enumerate(names)}, "csv": zero_url}
        zero_csv = csv_bytes(names, rows)
        names = ["time_s", "V_A", "balance_residual_ml"]
        rows = [[i / 128, 20 - 19 * math.exp(-(i / 128) / 6), 0.] for i in range(129)]
        self.transient = {"summary": {"schema_version": 1, "backend": "hybrid_bdf", "status": "completed_transient",
                         "time_basis": "absolute_seconds", "initial_sample_included": True, "duration_s": 1,
                         "accepted_steps": 128, "max_balance_error_ml": 0., "event_count": 0,
                         "channels": [{"name": name, "unit": "s" if name == "time_s" else "mL"} for name in names]},
                         "series": {name: [row[j] for row in rows] for j, name in enumerate(names)},
                         "csv": wave_url, "event_csv": event_url, "event_preview": []}
        self.responses = {"/api/examples": smoke.encode({"solver": True}),
                          "/api/run": smoke.encode(self.zero), zero_url: zero_csv,
                          "/api/transient": smoke.encode({"available": True, "profile": True}),
                          "/api/transient/run": smoke.encode(self.transient), wave_url: csv_bytes(names, rows),
                          event_url: b"time_s,subject,kind\r\n"}
        self.pins = {name: char * 40 for name, char in zip(sorted(smoke.PINS), "abcd")}
        self.package = {"sha256": "e" * 64, "bytes": 2048}
        self.inventory = {"platform": "linux-x86_64-ubuntu-24.04", "source_revisions": self.pins,
                          "files": {name: {"sha256": hashlib.sha256(name.encode()).hexdigest(), "bytes": len(name)}
                                    for name in ("bin/eon-cardio0d", "bin/eon-transient", "gui/server.py",
                                                 "gui/transient_bridge.py", "gui/native_process.py")}}

    @contextmanager
    def server(self):
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_GET(self):
                self.reply(None)
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                self.reply(raw)
            def reply(self, raw):
                owner.requests.append((self.command, self.path, raw))
                value = owner.responses[self.path]
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8" if self.path.endswith(".csv") else "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(value)))
                self.end_headers()
                self.wfile.write(value)
        service = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:" + str(service.server_port) + "/"
        finally:
            service.shutdown()
            thread.join()
            service.server_close()

    def capture(self):
        with self.server() as url:
            return smoke.run_http_smoke(url, self.output)

    def replace_raw(self, name, raw):
        (self.output / name).write_bytes(raw)
        capture = smoke.parse((self.output / "capture.json").read_bytes())
        capture["files"][name] = smoke.identity(self.output / name)
        (self.output / "capture.json").write_bytes(smoke.encode(capture))

    def test_actual_http_capture_two_requests_and_zero_dispatch_replay(self):
        metrics = self.capture()
        posted = [(path, raw) for method, path, raw in self.requests if method == "POST"]
        self.assertEqual(posted, [("/api/run", smoke.encode(smoke.zero_d_input())),
                                  ("/api/transient/run", smoke.encode(smoke.transient_input()))])
        self.assertTrue(metrics["zero_d"]["periodic_converged"])
        self.assertIsNone(metrics["transient"]["periodic_converged"])
        self.assertIsNone(metrics["zero_d"]["native_exit_code_observed"])
        self.assertEqual((self.output / "zero-d/waveform.csv").read_bytes(), self.responses[self.zero["csv"]])
        retained = smoke.bind_candidate(self.output, self.inventory, self.package)
        receipt = self.work / "smoke.json"
        receipt.write_bytes(smoke.encode({"package": self.package, "source_revisions": self.pins,
            "standalone": metrics, "standalone_evidence": retained}))
        with mock.patch.object(smoke.HTTPConnection, "request", side_effect=AssertionError("offline replay dispatched HTTP")):
            binding = smoke.verify(self.output, receipt)
        self.assertFalse(binding["release_qualified"])

    def test_original_csv_tampering_and_extra_binary_are_rejected(self):
        self.capture()
        path = self.output / "zero-d/waveform.csv"
        original = path.read_bytes()
        path.write_bytes(b"x" * len(original))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            smoke.verify_capture(self.output)
        path.write_bytes(original)
        extra = self.output / "payload.exe"
        extra.write_bytes(b"not evidence")
        with self.assertRaisesRegex(ValueError, "members"):
            smoke.verify_capture(self.output)

    def test_nonconvergence_is_not_mislabeled_completed_periodic(self):
        self.capture()
        self.zero["summary"]["converged"] = False
        self.replace_raw("zero-d/response.json", smoke.encode(self.zero))
        with self.assertRaisesRegex(ValueError, "native exit 2"):
            smoke.verify_capture(self.output)

    def test_transient_periodic_claim_and_wrong_series_are_rejected(self):
        self.capture()
        self.transient["summary"]["converged"] = False
        self.replace_raw("transient/response.json", smoke.encode(self.transient))
        with self.assertRaisesRegex(ValueError, "must not claim periodic"):
            smoke.verify_capture(self.output)
        del self.transient["summary"]["converged"]
        self.transient["series"]["V_A"][50] += .1
        self.replace_raw("transient/response.json", smoke.encode(self.transient))
        with self.assertRaisesRegex(ValueError, "series differs"):
            smoke.verify_capture(self.output)

    def test_finite_analytic_error_missing_rows_and_bad_event_inventory(self):
        self.capture()
        original = (self.output / "zero-d/waveform.csv").read_bytes()
        self.replace_raw("zero-d/waveform.csv", original.replace(b"1500.0", b"1499.0"))
        with self.assertRaisesRegex(ValueError, "analytic pressure/flow"):
            smoke.verify_capture(self.output)
        self.replace_raw("zero-d/waveform.csv", b"\r\n".join(original.split(b"\r\n")[:-2]) + b"\r\n")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            smoke.verify_capture(self.output)
        self.replace_raw("zero-d/waveform.csv", original)
        self.replace_raw("transient/events.csv", b"time_s,subject,kind\n0.5,A,unexpected\n")
        with self.assertRaisesRegex(ValueError, "event inventory"):
            smoke.verify_capture(self.output)

    def test_wrong_package_source_missing_binary_and_release_claim_are_rejected(self):
        metrics = self.capture()
        bad = dict(self.inventory, files={})
        with self.assertRaisesRegex(ValueError, "identity"):
            smoke.bind_candidate(self.output, bad, self.package)
        bad = dict(self.inventory, source_revisions=dict(self.pins, gui_cardio0d="short"))
        with self.assertRaisesRegex(ValueError, "source revisions"):
            smoke.bind_candidate(self.output, bad, self.package)
        retained = smoke.bind_candidate(self.output, self.inventory, self.package)
        receipt = self.work / "smoke.json"
        receipt.write_bytes(smoke.encode({"package": dict(self.package, sha256="f" * 64),
            "source_revisions": self.pins, "standalone": metrics, "standalone_evidence": retained}))
        with self.assertRaisesRegex(ValueError, "smoke/evidence binding"):
            smoke.verify(self.output, receipt)
        binding = smoke.parse((self.output / "binding.json").read_bytes())
        binding["release_qualified"] = True
        (self.output / "binding.json").write_bytes(smoke.encode(binding))
        with self.assertRaisesRegex(ValueError, "binding"):
            smoke.verify(self.output)

    def test_retain_exact_raw_capture_and_no_overwrite(self):
        self.capture()
        target = self.work / "retained"
        smoke.retain(target, self.output, self.inventory, self.package)
        for name in smoke.RAW_FILES | {"capture.json"}:
            self.assertEqual((target / name).read_bytes(), (self.output / name).read_bytes())
        with self.assertRaises(FileExistsError):
            smoke.retain(target, self.output, self.inventory, self.package)

    def test_loopback_existing_destination_and_foreign_result_guards(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            smoke.run_http_smoke("https://example.com/", self.output)
        self.output.mkdir()
        with self.server() as url:
            with self.assertRaises(FileExistsError):
                smoke.run_http_smoke(url, self.output)
        self.assertFalse(self.requests)
        self.output.rmdir()
        self.zero["csv"] = "http://elsewhere.test/private.csv"
        self.responses["/api/run"] = smoke.encode(self.zero)
        with self.server() as url:
            with self.assertRaisesRegex(ValueError, "result URL"):
                smoke.run_http_smoke(url, self.output)
        self.assertEqual(len(self.requests), 2)


if __name__ == "__main__":
    unittest.main()
