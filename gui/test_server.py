"""End-to-end tests. Set EON_EXE to select a non-default build."""
import csv
from http.client import HTTPConnection
import io
import json
import os
from threading import Thread
import unittest

if __package__:
    from .server import DEFAULT_EON, MAX_POINTS, ModelServer
else:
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
            "mixed", "mixed_r", "liang_biv", "liang_fontan", "ks_full", "ks_simple", "sharma"])
        for name in index["examples"]:
            with self.subTest(name=name):
                model = self.request("/api/examples/" + name)
                encoded = self.request("/api/yaml", model)
                self.assertEqual(self.request("/api/parse", encoded), model)
                self.assertEqual(self.request("/api/parse", {"text": json.dumps(model["config"])}), model)

    def test_reject_invalid_imports(self):
        for text in [
            "hr: 80\nhr: 90\nmodules: [{type: Junction, name: a}]",
            '{"hr":75,"modules":[{"type":"Junction","name":"a","name":"b"}]}',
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

    def test_native_solver(self):
        if not self.server.available:
            self.skipTest("Build the C++ CLI or set EON_EXE to exercise /api/run")
        model = self.request("/api/examples/mixed")
        result = self.request("/api/run", model)
        self.assertTrue(result["summary"]["converged"])
        self.assertGreater(result["summary"]["CO_L_min"], 0)
        self.assertEqual(len(result["series"]["P_LV"]), model["config"]["steps_per_cycle"])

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
