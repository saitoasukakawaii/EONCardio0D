"""Build a self-contained evidence viewer from the verified numeric archive."""
import argparse
import json
from pathlib import Path

from common import ROOT, calibrated, read
from audit_ozturk import audit


def number(raw):
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return raw
    return int(value) if value.is_integer() else value


def data():
    result = {}
    for folder, tables in (("main", ("registration", "frames", "pressures")),
                           ("source", ("tables", "traces")),
                           ("measured", ("paths", "filters", "measurements", "waves", "averages",
                                         "overlap", "periods"))):
        for table in tables:
            result[table] = [{key: number(v) for key, v in row.items()}
                             for row in read(ROOT/folder/(table+".csv"))]
    result["curves"] = {
        r["panel"]+"_"+r["case"]: calibrated(ROOT/"source", r["panel"], r["case"])
        for r in result["traces"]
    }
    result["ink"] = {
        row["source"]: [[int(r["x"]), int(r["y"])] for r in
                        read(ROOT/"main"/("ink_"+row["source"]+".csv"))]
        for row in result["registration"] if row["shift_ml"] == 0
    }
    return result


def build(dest, exe):
    audit(exe)
    raw = json.dumps(data(), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    html = (ROOT/"report.html").read_text(encoding="utf-8")
    js = (ROOT/"report.js").read_text(encoding="utf-8")
    html = html.replace("<!--SCRIPT-->", js).replace("<!--DATA-->", raw.replace("<", r"\u003c"))
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_bytes(html.encode())
    print(dest, dest.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--trace", type=Path, required=True)
    args = parser.parse_args()
    build(args.out, args.trace.resolve())
