"""Exercise the file and process contracts used by the editor and validation scripts."""
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class CliTests(unittest.TestCase):
    exe = None

    def setUp(self):
        if self.exe is None:
            self.skipTest("Run test_cli.py with the path to eon-cardio0d")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.case = self.folder / "模型 case.json"
        self.output = self.folder / "结果 output"

    def invoke(self, config, *options, code=0, output=None):
        source = json.dumps(config).encode()
        self.case.write_bytes(source)
        process = subprocess.run(
            [self.exe, self.case, "--out", output or self.output, *options],
            cwd=self.folder, capture_output=True, timeout=30,
        )
        self.assertEqual(process.returncode, code, process.stderr)
        self.assertEqual(self.case.read_bytes(), source)
        if code == 1:
            self.assertEqual(process.stdout, b"")
            self.assertIn(b"eon-cardio0d:", process.stderr)
            self.assertFalse(self.output.exists())
            self.assertFalse(self.case.with_suffix(".csv").exists())
            return
        self.assertEqual((self.output / self.case.name).read_bytes(), process.stdout)
        with (self.output / self.case.with_suffix(".csv").name).open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertTrue(rows)
        for row in rows:
            self.assertNotIn(None, row)
            self.assertNotIn(None, row.values())
        return json.loads(process.stdout), rows

    def test_flow_boundary_without_pressure_reservoir(self):
        for method, supply in (("backward_euler", 2), ("rk4", -2)):
            with self.subTest(method=method):
                cfg = dict(hr=60, integrator=method, modules=[
                    dict(type="Junction", name="J", Qsource=supply),
                    dict(type="C", name="S", Vinit=10, C=1),
                    {"type": "R", "name": "Q_feed", "from": "J", "to": "S", "R": 1},
                ])
                summary, rows = self.invoke(cfg, "--steps", "4", "--cycles", "2", "--diagnostics", code=2)
                self.assertFalse(summary["converged"])
                self.assertEqual(summary["cycles"], 2)
                self.assertIn("boundary_net_ml", summary)
                self.assertAlmostEqual(summary["boundary_net_ml"], 2 * supply)
                self.assertLess(summary["volume_max_drift_ml"], 1e-8)
                transport, = summary["diagnostics"]["branch_transport"]
                self.assertAlmostEqual(transport["net_ml"], supply)
                self.assertIn(summary["beat_error_channel"], rows[0])
                columns = ["phase_s", "P_J", "P_S", "V_J", "V_S", "Q_feed"]
                if method == "rk4":
                    columns.append("Mean_Q_feed")
                self.assertEqual(list(rows[0]), columns)
                self.assertEqual([float(r["phase_s"]) for r in rows], [.25, .5, .75, 1.])
                self.assertAlmostEqual(float(rows[-1]["V_S"]), 10 + 2 * supply)

    def test_invalid_options_and_overwrite_protection(self):
        cfg = dict(hr=60, modules=[dict(type="C", name="S", Vinit=10, C=1)])
        self.invoke(cfg, code=1, output=self.folder)  # JSON output would replace the input.
        self.invoke(cfg, "--steps", "2.5", code=1)
        self.invoke(cfg, "--out", code=1)

    def test_output_uses_replaced_network(self):
        cfg = dict(hr=60, modules=[
            dict(type="C", name="A", Vinit=10, C=1),
            dict(type="C", name="B", Vinit=8, C=1),
            {"type": "RCR", "name": "bed", "from": "A", "to": "B", "Vinit": 2,
             "C": 1, "Rp": .25, "Rd": .75},
        ])
        summary, rows = self.invoke(cfg, "--replace-rcr", "bed", "B", "--steps", "2")
        self.assertTrue(summary["converged"])
        self.assertNotIn("boundary_net_ml", summary)
        self.assertNotIn("diagnostics", summary)
        self.assertEqual(summary["volume_initial_ml"], 20)
        self.assertEqual(list(rows[0]), ["phase_s", "P_A", "P_B", "V_A", "V_B", "Q_bed"])
        self.assertEqual(len(rows), 2)

    def test_cuff_uses_the_full_absolute_time_grid(self):
        cfg = dict(hr=60, integrator="rk4", steps_per_cycle=4, max_cycles=2, modules=[
            dict(type="Cuff", start_s=.25, inflate_s=.5, hold_s=.5, deflate_s=.5, peak_mmhg=1),
            dict(type="Pressure", name="A", P=0),
            {"type": "CuffSegment", "name": "arm", "from": "A", "to": "B", "V0": 10,
             "Pinit": 0, "R": 10, "a": .1, "b": .1, "transmission": .5},
            dict(type="Pressure", name="B", P=0),
        ])
        self.invoke(cfg, "--diagnostics", code=1)
        summary, rows = self.invoke(cfg)
        self.assertEqual(summary["mode"], "cuff_transient")
        self.assertEqual(summary["duration_s"], 2)
        self.assertEqual(summary["dt_s"], .25)
        self.assertNotIn("converged", summary)
        self.assertLess(summary["volume_max_residual_ml"], 1e-8)
        self.assertEqual([float(r["time_s"]) for r in rows], [i / 4 for i in range(1, 9)])
        self.assertEqual([float(r["command_mmhg"]) for r in rows], [0, .5, 1, 1, 1, .5, 0, 0])
        for row in rows:
            self.assertAlmostEqual(float(row["Ptm_arm"]), float(row["P_arm"]) - .5 * float(row["cuff_mmhg"]))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: test_cli.py <path to eon-cardio0d>")
    CliTests.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
