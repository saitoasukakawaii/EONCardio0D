import csv
import tempfile
import unittest
from pathlib import Path

from verify import HERE, export_configs, mynard, parameters, read


class TestInverse(unittest.TestCase):
    def setUp(self):
        self.folder = HERE/"evidence"
        self.params = parameters(self.folder)

    def test_scores(self):
        rows = read(self.folder/"scores.csv")
        self.assertEqual(len(rows), 106)
        self.assertEqual(len({(r["model"],r["case"],r["metric"],r["role"]) for r in rows}), len(rows))
        for r in rows:
            delta = float(r["value"])-float(r["target"])
            self.assertAlmostEqual(delta,float(r["delta"]))
            self.assertEqual(str(abs(delta)<=float(r["limit"])),r["passed"])
        for name, role, size, passes in [("varanis","fit",3,3), ("varanis","holdout",30,30),
                                        ("rc","fit",2,2), ("rcr","fit",2,2),
                                        ("rc","transfer",20,1), ("rcr","transfer",20,1),
                                        ("rate_start","rate_fit",10,9), ("rate_start","rate_holdout",10,8)]:
            subset = [r for r in rows if r["model"]==name and r["role"]==role]
            self.assertEqual((len(subset),sum(r["passed"]=="True" for r in subset)),(size,passes))

    def test_native_valve(self):
        result = list(mynard(self.folder,*self.params["mynard"]))
        self.assertTrue(all(x["passed"] for x in result))
        with self.assertRaises(ValueError):
            list(mynard(self.folder,.15))

    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            export_configs(Path(d),*self.params["varanis"])
            files = list(Path(d).glob("*.yaml"))
            self.assertEqual(len(files),6)
            for f in files:
                self.assertEqual(f.read_text(),(self.folder/"calibrated"/f.name).read_text())

    def test_modified_fit(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path/"trials.csv").write_bytes((self.folder/"trials.csv").read_bytes())
            rows = read(self.folder/"fits.csv")
            for key, value in (("stop","evaluation_limit"),("estimate","0.5"),("loss","nan")):
                with (path/"fits.csv").open("w") as f:
                    writer = csv.DictWriter(f, list(rows[0]))
                    writer.writeheader()
                    writer.writerows([dict(rows[0],**{key:value}),*rows[1:]])
                with self.assertRaises(ValueError):
                    parameters(path)


if __name__=="__main__":
    unittest.main()
