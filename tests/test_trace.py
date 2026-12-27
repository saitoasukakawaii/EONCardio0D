"""Black-box tests of streaming CSV and paired observations."""
import csv
import io
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest

TRACE = Path(sys.argv.pop(1)).resolve()
SIGNAL = ("signal", "time", "value")
PV = ("pv", "p", "v")
PHASES = ("phases", "t", "p", "q", "--split", "1")


def call(data, args=SIGNAL, ok=True):
    result = subprocess.run([TRACE, *args], input=data.encode(), capture_output=True)
    if ok:
        if result.returncode or result.stderr:
            raise AssertionError(result.stderr)
        return json.loads(result.stdout)
    if result.returncode != 2 or result.stdout or not result.stderr:
        raise AssertionError((args, data[:40], result))


class Trace(unittest.TestCase):
    def test_observed_time(self):
        data = '\ufeff"unused,1",value,"time",x\r\n"a""\nb",1e-3,1,x\r\n, 8 ,1.5,"q"\r\n,.3,7,'
        a = call(data)
        self.assertEqual(a["points"], 3)
        self.assertEqual(a["duration_s"], 6.)
        self.assertAlmostEqual(a["integral"], 4.0005*.5+4.15*5.5)
        self.assertAlmostEqual(a["time_mean"], a["integral"]/6)
        self.assertAlmostEqual(a["sample_mean"], (8+.001+.3)/3)
        self.assertEqual(a["negative_integral"], 0)

    def test_events(self):
        text = "time,value\n0,2\n1,4\n1,-6\n3,2\n"
        call(text, ok=False)
        a = call(text, SIGNAL+("--allow-repeated",))
        self.assertEqual(a["repeated_intervals"], 1)
        self.assertAlmostEqual(a["integral"], -1)
        self.assertAlmostEqual(a["positive_integral"], 3.5)
        self.assertAlmostEqual(a["negative_integral"], 4.5)
        for data in ("1,1\n1,2", "2,2\n1,1"):
            call("time,value\n"+data, SIGNAL+("--allow-repeated",), False)

    def test_invalid_csv(self):
        for data in ("", " ", "time,value", "time,value\n1,2", "value,time,value\n0,0,0\n1,1,1",
                     "time,value\n1,0\n2,1,\n", "a,b\n1,2\n3,4", 'time,value\n0,0\n1,"3"q',
                     'time,value\n0,0\n1,0"3"', 'time,value\n0,0\n1,"3', "time,value\n0,0\n1",
                     "time,value\n0,0\n1,1\n\n", 'time,value\n0,0\n1,""'):
            call(data, ok=False)
        for value in ("nan", "-inf", "0x20", "1-2", "1e500", "1e-500", "1\0", "--1", " "):
            call(f"time,value\n0,0\n1,{value}\n", ok=False)
        for args in ((), ("signal",), ("other", "time", "value"), ("signal", "time", "time"),
                     SIGNAL+("--chord",), PV+("--allow-repeated",), SIGNAL+("",)):
            call("time,value\n0,0\n1,2", args, False)

    def test_work(self):
        def curve(items, close=False):
            return call("id,v,p\n"+"".join(f"0,{v},{p}\n" for p, v in items),
                        PV+(("--chord",) if close else ()))
        samples = [(10, 20), (10, 60), (100, 60), (100, 30)]
        a = curve(samples)
        self.assertNotIn("loop_work_j", a)
        self.assertEqual(a["volume_min_index"], 0)
        self.assertEqual(a["volume_max_index"], 1)
        self.assertAlmostEqual(a["path_work_j"], 2600*133.322e-6)
        b, c = curve(samples, True), curve(reversed(samples), True)
        self.assertAlmostEqual(b["loop_work_j"], 3150*133.322e-6)
        self.assertAlmostEqual(b["closure_correction_j"], 550*133.322e-6)
        for field in ("path_work_j", "loop_work_j", "closure_correction_j"):
            self.assertAlmostEqual(b[field], -c[field])
        # A large common pressure offset changes the open path, but its
        # contribution cancels exactly in the closed polygon.
        d = curve([(p+1e12, v) for p, v in samples], True)
        self.assertAlmostEqual(b["loop_work_j"], d["loop_work_j"])
        call("p,v\n1,2", PV, False)
        call("p,v\n1,2\n1e220,1e123", PV, False)

    def test_phase_metrics(self):
        s = "q,t,p\n-3,0,120\n5,4,80"
        direct = call(s, PHASES)
        split = call("q,t,p\n-3,0,120\n-1,1,110\n0,1.5,105\n5,4,80", PHASES)
        self.assertEqual(direct.pop("points"), 2)
        self.assertEqual(split.pop("points"), 4)
        self.assertEqual(split, direct)
        self.assertEqual(direct["pulsatility_index"], 8)
        self.assertAlmostEqual(direct["diastolic_systolic_ratio"], 3.25)
        self.assertAlmostEqual(direct["diastolic_filling_pct"], 100*6.5/8.5)
        self.assertAlmostEqual(direct["diastolic_resistance_index"], (95/(6.5/3))/(115/2))
        self.assertEqual(direct["systole"]["net_ml"], -2)
        self.assertEqual(direct["diastole"]["reverse_ml"], .25)
        # D/S and DF integrate |q|. Only PI uses the signed mean flow.
        sign = call("q,t,p\n3,0,120\n-5,4,80", PHASES)
        self.assertEqual(sign["pulsatility_index"], -8)
        self.assertEqual(sign["diastolic_filling_pct"], direct["diastolic_filling_pct"])
        for args in (PHASES[:4], PHASES[:-1], PHASES+("--chord",),
                     PHASES[:4]+("--time", "1"), PHASES[:3]+("p", "--split", "1"),
                     PHASES[:3]+("x", "--split", "1")):
            call(s, args, False)
        for value in ("4", "-1", "0", "5", "nan", "1.0ms"):
            call(s, PHASES[:-1]+(value,), False)
        for text in ("q,t,p\n-2,0,10\nnan,4,10", "q,t,p\n3,0,10\n4,4,inf"):
            call(text, PHASES, False)

    def test_phase_denominators(self):
        def plateau(a, b, p=40):
            s = f"q,t,p\n{a},0,{p}\n{a},1,{p}\n{b},1,80\n{b},2,80\n"
            call(s, PHASES, False)
            out = call(s, PHASES+("--allow-repeated",))
            self.assertEqual(out["repeated_intervals"], 1)
            return tuple(out[k] for k in ("pulsatility_index", "diastolic_systolic_ratio",
                                          "diastolic_filling_pct", "diastolic_resistance_index"))
        self.assertEqual(plateau(0, 0), (None, None, None, None))
        self.assertEqual(plateau(0, 1), (2, None, 100, None))
        self.assertEqual(plateau(1, 0), (2, 0, 0, None))
        self.assertEqual(plateau(1, -1), (None, 1, 50, 2))
        self.assertEqual(plateau(1, 1, 0), (0, 1, 50, None))

    def test_random_points(self):
        rng = random.Random(246)
        text = io.StringIO()
        writer = csv.writer(text)
        writer.writerow(["value", "time", 'field"ignored'])
        t, v, areas = 0., 0., []
        writer.writerow([v, t, ""])
        for i in range(1500):
            dt, u = rng.random(), rng.uniform(-1e3, 1e3)
            t += dt
            writer.writerow([u, t, "a,b" if i % 2 else 'a"b'])
            cuts = [0., 1.]
            if v*u < 0:
                cuts.insert(1, -v/(u-v))
            for a, b in zip(cuts, cuts[1:]):
                areas.append((b-a)*dt*(v+.5*(a+b)*(u-v)))
            v = u
        out = call(text.getvalue())
        self.assertAlmostEqual(out["integral"], math.fsum(areas), places=7)
        self.assertAlmostEqual(out["positive_integral"], math.fsum(x for x in areas if x > 0), places=7)
        self.assertAlmostEqual(out["negative_integral"], -math.fsum(x for x in areas if x < 0), places=7)


if __name__ == "__main__":
    unittest.main()
