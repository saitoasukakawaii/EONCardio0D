"""Transcribe Curcio et al. (2020), Tables 3 and 4, CC BY, DOI 10.1155/2020/7936895."""
import argparse
import csv
import hashlib
import io
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
XML_SHA = "fb7e32a583484c58ee155118809edf076b541f99e0b6619f4485de6c6a4b6d41"
FIELDS = """t0 tend dt start stop v0 p0 k rv ca cv va_zero cut sat pa_set total loss
hr_min hr_max work_min work_max r_min r_max vv_min vv_max sf refill
vv_min0 vv_max0 pa0 s0 se0 va0 vv0 vv_zero0 pv0 hr_max0 systole hr0 diastole
work0 r0 peripheral0 co0 es0 ed0 es_target0 ed_target0 ped0 pes0 bleed0 refill0
J J_nobase""".split()
INPUTS = FIELDS[5:16]+FIELDS[17:25]+["refill"]


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def csvtext(header, rows):
    dst = io.StringIO()
    w = csv.writer(dst, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return dst.getvalue()


def make_tables(path):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == XML_SHA, "expected PMC7781723 XML")
    tables = ET.fromstring(data).findall(".//table-wrap")
    def cells(index):
        return [["".join("".join(td.itertext()).split()).replace("−", "-") for td in tr]
                for tr in list(tables[index-1].iter("tr"))[1:]]

    names = {}
    rows = []
    for name, (label, unit, *vals) in zip(FIELDS, cells(3), strict=True):
        require(len(vals) == 4, label)
        if label.startswith("∗"):
            names[label[1:]] = name
        rows.append((name, label, unit, *vals))
    ranks = [(int(rank), names[label], *v) for rank, label, *v in cells(4)]
    require(len(names) == len(ranks) == 16, "expected 16 free parameters")
    return {
        "table3.csv": csvtext(["name", "symbol", "unit", "1", "2", "3", "4"], rows),
        "table4.csv": csvtext(["rank", "parameter", "co", "pa", "hr", "total"], ranks),
    }


def columns(text=None):
    if text is None:
        text = (HERE / "table3.csv").read_text(encoding="utf8")
    rows = list(csv.DictReader(io.StringIO(text)))
    require([r["name"] for r in rows] == FIELDS, "unexpected Table 3 rows")
    return [{r["name"]: r[str(i)] for r in rows} for i in range(1, 5)]


def header(text=None):
    out = """// Generated from Curcio et al. (2020), Table 3 by tables.py, CC BY.
#pragma once
#include "curcio.hpp"

namespace study {
using namespace eon::cardio::experimental::meanloop;
using curcio::Inputs;
struct Case {
    Inputs inputs;
    double start, stop, loss;
    double es, ed, va, vv, drive, pv; // printed initial values
};
inline constexpr std::array<Case,4> cases{{
"""
    for col in columns(text):
        def group(names):
            return ",".join(col[name] for name in names)
        require(group(["t0", "tend", "dt", "sf"]) == "0,500,0.01,-1", "time grid or loop")
        out += "    {{" + group(INPUTS[:11]) + ",\n      " + group(INPUTS[11:]) + "},\n"
        out += "     " + group("start stop loss es0 ed0 va0 vv0 se0 pv0".split()) + "},\n"
    out += "}};\n} // namespace study\n"
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("xml", type=Path)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    files = make_tables(args.xml)
    files["profiles.hpp"] = header(files["table3.csv"])
    for filename, expected in files.items():
        path = HERE / filename
        if args.write:
            path.write_bytes(expected.encode())
        require(path.read_text(encoding="utf8") == expected, filename)
    print("Tables 3 and 4 and all four C++ cases match the source transcription.")


if __name__ == "__main__":
    main()
