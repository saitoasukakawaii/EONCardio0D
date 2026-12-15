import csv
import math
from pathlib import Path
import unittest
from zipfile import ZipFile

from identify import identify
from replay import inspect, cases, periodic, pressure, TABLE3, PAPER_MMHG


class Pulsatile(unittest.TestCase):
    def test_inverse(self):
        for period, ts, r, c in ((.8, .27, .95, 1.6), (1.2, .3, 1.8, .4), (.6, .35, .65, 3)):
            tau = r*c
            peak = 240.
            sbp = r*peak*math.expm1(-ts/tau)/math.expm1(-period/tau)
            dbp = sbp*math.exp(-(period-ts)/tau)
            mean = peak*ts*r/period
            relative = identify(sbp, dbp, mean, period)
            self.assertNotIn("stroke_ml", relative)
            self.assertAlmostEqual(relative["tau_s"], tau)
            self.assertAlmostEqual(relative["ejection_s"], ts)
            for scale in (.5, 1., 2.):
                result = identify(sbp, dbp, mean, period, c*scale)
                self.assertAlmostEqual(result["resistance_mmhg_s_ml"], r/scale)
                self.assertAlmostEqual(result["stroke_ml"], peak*ts*scale)

    def test_reject(self):
        for bad in ((120, 80, 95, 1), (120, 80, 120, 1), (80, 80, 80, 1),
                    (120, 0, 100, 1), (120, 80, 105, 0), (120, 80, 105, 1, -1),
                    (math.nan, 80, 105, 1), (120, 80, 105, 1, math.inf)):
            with self.assertRaises(ValueError):
                identify(*bad)

    def test_periodic(self):
        for _, period, params, _, _ in cases():
            p0 = periodic(period, *params)
            self.assertAlmostEqual(pressure(0, p0, *params), p0)
            self.assertAlmostEqual(pressure(period, p0, *params), p0)

    def test_raw_archive(self):
        with Path(__file__).with_name("baseline.csv").open() as f:
            summary = iter(list(csv.DictReader(f)))
        with ZipFile(Path(__file__).with_name("traces.zip")) as archive:
            self.assertEqual(len(archive.namelist()), 54)
            for name, period, params, initial, grids in cases():
                for n in grids:
                    stem = f"{name}-{n}"
                    raw = archive.read(stem+".csv").decode()
                    values = list(map(float, archive.read(stem+".txt").split()))
                    self.assertEqual(values, [int(params[0]), period, *params[1:], .05, initial, n])
                    self.assertEqual(archive.read(stem+".log"), b"")
                    observed = inspect(raw, name, period, params, initial, n)
                    saved = next(summary)
                    for k, v in observed.items():
                        if isinstance(v, str):
                            self.assertEqual(saved[k], v)
                        else:
                            self.assertTrue(math.isclose(float(saved[k]), v, abs_tol=1e-10, rel_tol=1e-10))

    def test_frozen_table(self):
        with Path(__file__).with_name("baseline.csv").open() as f:
            rows = list(csv.DictReader(f))
        expected = [(name, n) for name, _, _, _, grids in cases() for n in grids]
        self.assertEqual([(r["case"], int(r["steps"])) for r in rows], expected)
        failures = 0
        for row in rows:
            if not row["case"].startswith("bandola"):
                continue
            for key in ("rc", "rcr"):
                for field, ref in zip(("max", "min"), TABLE3):
                    label = key+"_"+field
                    delta = float(row[label])-ref
                    self.assertAlmostEqual(float(row[label+"_delta"]), delta)
                    ok = abs(delta) <= PAPER_MMHG
                    self.assertEqual(row[label+"_status"], "PASS" if ok else "FAIL")
                    failures += not ok
        self.assertEqual(failures, 38)


if __name__ == "__main__":
    unittest.main()
