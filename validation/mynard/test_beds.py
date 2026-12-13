"""Independent DC and transient checks of the 0D pressure-dependent bed."""
import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent


class Beds(unittest.TestCase):
    def solve(self, model, steady=True):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            if isinstance(model, dict):
                path = root / "probe.json"
                path.write_text(json.dumps(model), encoding="utf-8")
            else:
                path = HERE / model
            out = root / "out"
            proc = subprocess.run([str(self.exe), str(path), "--out", str(out)],
                                  capture_output=True, text=True, timeout=40)
            # The analytic transient intentionally stops before steady state.
            self.assertEqual(proc.returncode, 0 if steady else 2, proc.stderr)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["converged"], steady)
            self.assertLess(summary["volume_max_drift_ml"], 1e-8)
            with (out / (path.stem + ".csv")).open(newline="") as stream:
                data = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(stream)]
            self.assertEqual(len(data), 400)
            self.assertTrue(all(math.isfinite(v) for r in data for v in r.values()))
            return summary, data

    def check_dc(self, name, net, targets):
        summary, data = self.solve(name)
        self.assertAlmostEqual(summary["boundary_net_ml"], net, delta=1e-6)
        for key, value in targets.items():
            self.assertLess(max(abs(r[key]-value) for r in data), 1e-7, key)
        print(name, "cycles", summary["cycles"], "q", data[-1]["Q_Micro"],
              "net", summary["boundary_net_ml"], "balance", summary["volume_max_drift_ml"])

    def test_generic(self):
        # At Q=10, resistance is 6, rather than the reference value of 10.
        self.check_dc("bed_generic.yaml", 6 + 15 - 101/11,
                      {"P_Art": 75, "P_Ven": 15, "Q_Micro": 10, "Q_Feed": 10, "Q_Drain": 10})

    def test_hepatic(self):
        self.check_dc("bed_hepatic.yaml", 27, {"P_HepArt": 75, "P_Lobule": 8,
                      "P_HepVen": 6.5, "Q_Feed": 5, "Q_HepaticIn": 5, "Q_PortalIn": 10,
                      "Q_Micro": 15, "Q_Drain": 15})

    @staticmethod
    def probe(source, sink):
        return {"hr": 60, "integrator": "rk4", "steps_per_cycle": 400, "max_cycles": 2,
                "tol": 1e-10, "modules": [
                    dict(source, name="A"),
                    {"type": "Bed", "name": "Micro", "from": "A", "to": "B",
                     "R0": 1, "Ptm0": 50, "Pzf": 10, "Pext": 5},
                    {"type": "Pressure", "name": "B", "P": sink}]}

    def test_nonlinear_relaxation(self):
        # u=P_A-15 obeys u'=-u^2/40, u(0)=40. CSV contains seconds 1..2.
        obj = self.probe({"type": "C", "C": 1, "Pext": 5, "Vinit": 50}, 15)
        summary, data = self.solve(obj, steady=False)
        self.assertAlmostEqual(summary["boundary_net_ml"], 40/3 - 40, delta=1e-8)
        for i, row in enumerate(data, 1):
            t = 1 + i/400
            self.assertAlmostEqual(row["P_A"], 15 + 40/(1+t), delta=1e-8)
            self.assertAlmostEqual(row["Q_Micro"], 40/(1+t)**2, delta=1e-8)

    def test_cutoff_and_reverse_pressure(self):
        # At and below the transmural cutoff the bed carries no flow.
        # Above it, the sign follows the pressure gradient in either direction.
        for pa, pb, q in [(14, 4, 0), (15, 4, 0), (55, 65, -10)]:
            with self.subTest(pa=pa, pb=pb):
                _, data = self.solve(self.probe({"type": "Pressure", "P": pa}, pb))
                self.assertLess(max(abs(r["Q_Micro"]-q) for r in data), 1e-10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    Beds.exe = parser.parse_args().exe.resolve()
    unittest.main(argv=["test_beds.py"], verbosity=2)
