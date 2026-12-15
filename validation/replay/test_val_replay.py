"""Exercise archived evidence in isolation, without numerical integration."""
import csv
from pathlib import Path
import shutil
import tempfile
import unittest

from audit import ROOT, val_replay


class OriginalVAL(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/"literature").mkdir()
        for name in ("acceptance.csv", "curves.csv", "literature/metrics.csv"):
            shutil.copyfile(ROOT.parent/"val/evidence"/name, self.root/name)

    def test_original(self):
        counts, rows = val_replay(self.root)
        self.assertEqual(counts, dict(ks_simple=1, ks_full=1, sharma=6))
        self.assertEqual(len(rows), 25)
        for kind, n in (("half_dt", 11), ("extended", 10)):
            failed = [r for r in rows if r["variant"] == kind and r["baseline_gap"] > 0]
            self.assertEqual(len(failed), n)
            self.assertTrue(all(r["comparison_gap"] > 0 for r in failed))
        motion = next(r for r in rows if r["metric"] == "KG_left_min_mm" and r["variant"] == "half_dt")
        self.assertAlmostEqual(motion["comparison_gap"], 22.622685354)
        self.assertAlmostEqual(motion["delta"], -0.022964053)

    def reject(self, name, key, value, **match):
        path = self.root/name
        with path.open(newline="") as stream:
            data = list(csv.DictReader(stream))
        row = next(r for r in data if all(r[k] == v for k, v in match.items()))
        row[key] = value
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
        with self.assertRaises(ValueError):
            val_replay(self.root)

    def test_forged_pass(self):
        self.reject("acceptance.csv", "status", "PASS", group="paper", case="ks_full")

    def test_relaxed_limit(self):
        self.reject("acceptance.csv", "lower", "110", case="sharma", metric="P_LV_max")

    def test_duplicate_with_same_count(self):
        self.reject("acceptance.csv", "metric", "Q_AV_max_error_pct",
                    case="ks_simple", metric="P_LV_max_error_pct")

    def test_changed_curve(self):
        self.reject("curves.csv", "nrmse_pct", "3", case="sharma", channel="P_LV")

    def test_wrong_beat(self):
        self.reject("literature/metrics.csv", "beat", "18", case="ks_full_half_dt")

    def test_wrong_step(self):
        self.reject("literature/metrics.csv", "dt_s", "0.0001", case="ks_simple_half_dt")

    def test_nonfinite_comparison(self):
        self.reject("literature/metrics.csv", "P_LV_max", "nan", case="sharma_half_dt")


if __name__ == "__main__":
    unittest.main()
