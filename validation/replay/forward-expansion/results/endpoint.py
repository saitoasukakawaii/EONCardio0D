"""Locate residuals at the period boundary without dropping any samples from the test."""
import csv
from pathlib import Path

folder = Path(__file__).parent
for case in ("closed", "open", "control", "eq15", "closed_control", "eq11"):
    def select(name):
        with (folder / name).open() as f:
            return [r for r in csv.DictReader(f)
                    if r["case"] == case and r.get("substeps", "128") == "128"]

    native, ref = select("eon.csv"), select("reference.csv")
    err = [abs(float(a["qmv"])-float(b["qmv"])) for a, b in zip(native, ref)]
    i = err.index(max(err))
    print(case, "peak index", i, "max", max(err), "interior", max(err[1:-1]),
          "reference phase", float(ref[i]["time"]) % (60/73))
