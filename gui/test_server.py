"""End-to-end tests. Set EON_EXE to select a non-default build."""
import csv
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

if __package__:
    from . import server as bridge
    from .server import DEFAULT_EON, MAX_POINTS, ModelServer
else:
    import server as bridge
    from server import DEFAULT_EON, MAX_POINTS, ModelServer


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ModelServer(0, os.environ.get("EON_EXE", DEFAULT_EON))
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def request(self, path, obj=None, status=200, **headers):
        body = json.dumps(obj).encode() if obj is not None else None
        headers.setdefault("Content-Type", "application/json")
        conn = HTTPConnection(*self.server.server_address, timeout=100)
        try:
            conn.request("POST" if body is not None else "GET", path, body, headers)
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, data[:500])
            if response.getheader("Content-Type").startswith("text/csv"):
                return list(csv.DictReader(io.StringIO(data.decode())))
            result = json.loads(data)
            if status >= 400:
                self.assertTrue(result["error"])
            return result
        finally:
            conn.close()

    def test_examples_roundtrip(self):
        index = self.request("/api/examples")
        self.assertEqual(index["solver"], self.server.available)
        self.assertCountEqual(index["examples"], [
            "mixed", "mixed_r", "liang_biv", "liang_fontan", "ks_full", "ks_simple", "sharma", "sharma_sinus_fit",
            "ph4", "ph11", "ph20", "ph23", "mynard", "shi_hose_2009", "regazzoni", "cvsim6", "joint_sharma"])
        for name in index["examples"]:
            with self.subTest(name=name):
                model = self.request("/api/examples/" + name)
                encoded = self.request("/api/yaml", model)
                self.assertEqual(self.request("/api/parse", encoded), model)
                self.assertEqual(self.request("/api/parse", {"text": json.dumps(model["config"])}), model)

    def test_windows_solver_lookup(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "模型 工程"
            launcher = root / "dist" / "EONCardio0D"
            for location in [root / "build/Release", root / "build-windows/bin",
                             root / "build-windows/Release", launcher]:
                location.mkdir(parents=True)
                exe = location / "eon-cardio0d.exe"
                exe.touch()
                self.assertEqual(bridge.locate_solver(root, launcher, True), exe)
            self.assertEqual(bridge.locate_solver(root, launcher, False), root / "build/eon-cardio0d")

    def test_static_resource_types(self):
        for url, mime in [("/", "text/html"), ("/app.js", "text/javascript"),
                          ("/vendor/drawflow.min.js", "text/javascript"), ("/style.css", "text/css")]:
            with self.subTest(url=url):
                conn = HTTPConnection(*self.server.server_address, timeout=5)
                try:
                    conn.request("GET", url)
                    res = conn.getresponse()
                    self.assertEqual(res.status, 200)
                    self.assertEqual(res.getheader("Content-Type"), mime + "; charset=utf-8")
                    self.assertTrue(res.read().decode("utf-8"))
                finally:
                    conn.close()

    def test_port_collision_and_browser_fallback(self):
        busy = self.server.server_port
        with patch.object(bridge, "DEFAULT_PORT", busy):
            with bridge.bind_server(None, self.server.exe) as secondary:
                self.assertNotEqual(secondary.server_port, busy)
            with self.assertRaises(OSError):
                bridge.bind_server(busy, self.server.exe)
        url = f"http://127.0.0.1:{busy}/"
        with patch.object(bridge.webbrowser, "open", side_effect=OSError), patch("builtins.print") as log:
            bridge.open_browser(url)
            self.assertIn(url, log.call_args[0][0])

    def test_text_identifiers_and_scientific_notation(self):
        model = self.request("/api/parse", {"text": """
title: 心脏模型
hr: 75
tol: 1e-5
modules:
  - {type: C, name: 09, C: 1.2, Vinit: 100}
  - {type: C, name: NO, C: 1, Vinit: 40}
  - {type: R, name: 1e5, from: 09, to: NO, R: 0.5}
"""})
        self.assertEqual([m["name"] for m in model["config"]["modules"]], ["09", "NO", "1e5"])
        self.assertEqual(model["config"]["tol"], 1e-5)
        self.assertEqual(self.request("/api/parse", self.request("/api/yaml", model)), model)

    def test_stable_cycles_roundtrip(self):
        model = self.request("/api/examples/mixed")
        cfg = model["config"]
        cfg.pop("max_cycles", None)
        for count in (1, 3, 79):
            cfg["stable_cycles"] = count
            encoded = self.request("/api/yaml", model)
            self.assertEqual(self.request("/api/parse", encoded), model)
        for count in (0, -1, 1.5, "1", True, None, 80, 81):
            with self.subTest(count=count):
                cfg["stable_cycles"] = count
                self.request("/api/parse", {"text": json.dumps(cfg)}, 400)
        cfg.update(max_cycles=3, stable_cycles=3)
        self.request("/api/yaml", model, 400)

    def test_reject_invalid_imports(self):
        for text in [
            "hr: 80\nhr: 90\nmodules: [{type: Junction, name: a}]",
            '{"hr":75,"modules":[{"type":"Junction","name":"a","name":"b"}]}',
            '{"hr":75,"modules":[{"type":"Junction","name":23}]}',
            "hr: !!python/object:unknown {}\nmodules: []",
            "hr: 70\nmodules: [&a {type: Junction, name: a}, *a]",
            "hr: 75\nmodules: [{type: Unknown, name: a}]",
            "hr: 75\nmodules: [{type: R, name: a}]",
            "hr: 75\nmodules: [{type: Junction, name: a, R: 1}]",
            "hr: .inf\nmodules: [{type: Junction, name: a}]",
            'hr: "70"\nmodules: [{type: Junction, name: a}]',
            "hr: 70\nmodules: {type: Junction, name: a}",
        ]:
            with self.subTest(text=text):
                self.request("/api/parse", {"text": text}, 400)

    def test_loopback_guards(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.request("/api/examples", status=403, Host="elsewhere.test")
        self.request("/api/run", {}, 403, Origin="https://elsewhere.test")
        self.request("/api/parse", {}, 415, **{"Content-Type": "text/plain"})
        self.request("/../server.py", status=404)
        self.request("/api/results/missing.csv", status=404)

    def test_seated_leaflet(self):
        series = dict(phase_s=[i/1000 for i in range(200)],
                      Theta_rad_AV=[0]*45+[.3]*30+[0]*125,
                      Q_AV=[0]*45+[6]*20+[-2]*10+[0]*125,
                      P_AO=list(range(200)),P_SA=list(range(200)))
        event = bridge.valve_window(series)
        self.assertEqual(event["time"],.075)
        self.assertEqual(event["series"]["P_AO"],list(range(45,176)))
        series["Q_AV"][80] = -1.
        self.assertIsNone(bridge.valve_window(series))
        series["Q_AV"][80] = 0.
        series["Theta_rad_AV"][-1] = .2
        self.assertIsNone(bridge.valve_window(series))
        cfg = bridge.parse_model(bridge.EXAMPLES["sharma"].read_text(encoding="utf-8"))
        self.assertEqual(len(bridge.sinus_landmarks(cfg)),10)
        cfg["hr"] += 1
        self.assertEqual(bridge.sinus_landmarks(cfg),[])

    def test_native_solver(self):
        if not self.server.available:
            self.skipTest("Build the C++ CLI or set EON_EXE to exercise /api/run")
        model = self.request("/api/examples/mixed")
        result = self.request("/api/run", model)
        self.assertTrue(result["summary"]["converged"])
        self.assertGreater(result["summary"]["CO_L_min"], 0)
        self.assertEqual(len(result["series"]["P_LV"]), model["config"]["steps_per_cycle"])

        self.assertEqual(result["summary"]["required_stable_cycles"], 1)
        self.assertGreaterEqual(result["summary"]["stable_cycles"], 1)
        model["config"]["stable_cycles"] = 3
        summary = self.request("/api/run", model)["summary"]
        self.assertTrue(summary["converged"])
        self.assertEqual(summary["required_stable_cycles"], 3)
        self.assertGreaterEqual(summary["stable_cycles"], 3)
        self.assertGreaterEqual(summary["cycles"], 4)
        del model["config"]["stable_cycles"]

        # Exit 2 preserves the last beat. The chart is thinned but the CSV is intact.
        model["config"].update(max_cycles=2, steps_per_cycle=3600, tol=1e-12)
        result = self.request("/api/run", model)
        self.assertFalse(result["summary"]["converged"])
        rows = self.request(result["csv"])
        self.assertEqual(len(rows), 3600)
        self.assertEqual(set(rows[0]), set(result["series"]))
        for name, values in result["series"].items():
            self.assertEqual(len(values), MAX_POINTS)
            for i in (0, MAX_POINTS//2, MAX_POINTS-1):
                row = i * (len(rows)-1) // (MAX_POINTS-1)
                self.assertEqual(values[i], float(rows[row][name]))

        model["config"]["modules"][4]["from"] = "missing_chamber"
        self.request("/api/run", model, 400)


if __name__ == "__main__":
    unittest.main()
