"""Recompute all graph measurements and compare against the stored evidence."""
import argparse
from hashlib import sha256
import math
from pathlib import Path
import tempfile

from analysis import generate
from common import ROOT, check, read
from extract import extract


def csv_digest(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def same_files(folder, other):
    files = sorted(p.name for p in folder.glob("*.csv"))
    check(files and files == sorted(p.name for p in other.glob("*.csv")), "unexpected CSV set")
    return files


def compare(folder, other):
    for name in same_files(folder, other):
        expected, actual = read(folder/name), read(other/name)
        check(len(expected) == len(actual), name)
        for n, (x, y) in enumerate(zip(expected, actual)):
            check(x.keys() == y.keys(), name)
            for field, value in x.items():
                if y[field] == value:
                    continue
                try:
                    ok = math.isclose(float(value), float(y[field]), abs_tol=2.e-11, rel_tol=1.e-10)
                except ValueError:
                    ok = False
                check(ok, (name, n, field, value, y[field]))


def main_figure(pdf=None):
    stored = ROOT/"main"
    cases = read(stored/"registration.csv")
    check(len(cases) == 6 and [int(r["within"]) for r in cases] == [0, 1, 0, 1, 0, 0],
          "registration distinction")
    checks = read(stored/"sensitivity.csv")
    check(len(checks) == 54 and all((r["within"] == "1") == (float(r["shift_ml"]) != 0.)
                                    for r in checks), "coverage sensitivity")
    for case in cases:
        points = read(stored/("ink_"+case["source"]+".csv"))
        check(len(points) == int(case["ink_pixels"]) and abs(float(case["dwork_j"])) < 1e-12
              and abs(float(case["dv_span_ml"])) < 1e-10, "overlay or translation")
    bars = read(stored/"pressures.csv")
    check(len(bars) == 4 and all(abs(float(r["difference"]))<.1 for r in bars), "PP bars")
    if pdf is not None:
        from figure5 import register
        with tempfile.TemporaryDirectory() as tmp:
            register(pdf, ROOT/"source", Path(tmp))
            compare(stored, Path(tmp))


def audit(exe, docx=None, xml=None, pdf=None):
    source, measured = ROOT/"source", ROOT/"measured"
    traces = read(source/"traces.csv")
    check(len(traces) == 30 and sum(int(x["vertices"]) for x in traces) == 49241, "vertices")
    check([(x["panel"], x["case"], x["copies"]) for x in traces if x["copies"] != "1"]
          == [("S3A", "LV", "4")], "overdraw")
    check(sum(int(x["behind_legend"]) for x in traces) == 13, "occlusion")
    for entry in traces:
        path = source/(entry["panel"]+"_"+entry["case"]+".csv")
        check(csv_digest(path) == entry["sha256"], f"coordinates changed in {path}")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        if docx is not None:
            extract(docx, xml, base/"raw")
            for f in same_files(source, base/"raw"):
                check(csv_digest(source/f) == csv_digest(base/"raw"/f), f)
        generate(source, exe, base/"graphs")
        compare(measured, base/"graphs")
    overlaps = read(measured/"overlap.csv")
    check(len(overlaps) == 12 and all(float(r["difference"]) == 0 for r in overlaps), "overlap")
    periods = read(measured/"periods.csv")
    check(len(periods) == 2 and all(float(r["low_s"])<1<float(r["high_s"]) for r in periods),
          "rounding interval")
    checks = read(measured/"measurements.csv")
    check(len(checks) == 23 and all(r["within"] == "1" for r in checks), "figure agreement")
    waves = read(measured/"waves.csv")
    check([r["shape_within"]+r["integral_within"] for r in waves] == ["11", "01", "01", "00"],
          "original hypothesis")
    check([int(r["shift"]) for r in waves] == [0, -9, -29, -29] and
          all(float(r["shifted_max_l_min"]) < 3e-6 for r in waves), "discrete fit")
    paths = read(measured/"paths.csv")
    rejected = {(r["panel"], r["case"], r["status"]) for r in paths if not r["loop_j"]}
    check(len(paths) == 16 and rejected == {("S2E", "H", "gap"), ("S3A", "LV", "last_segment")},
          "closure policy")
    check(max(float(x["comparison_j"]) for x in paths)<1e-9, "independent integral")
    filters = read(measured/"filters.csv")
    check(len(filters) == 5 and all(x["width"] == "29" and x["edges"] == "symmetric"
          and float(x["max_mmhg"]) < .00006 for x in filters), "exploratory smoothing")
    main_figure(pdf)
    print("Ozturk 2022: 30 unique vector traces. No full-circulation reproduction claimed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--docx", type=Path)
    parser.add_argument("--xml", type=Path)
    parser.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    if (args.docx is None) != (args.xml is None):
        parser.error("supply both --docx and --xml for source verification")
    audit(args.trace.resolve(), args.docx, args.xml, args.pdf)
