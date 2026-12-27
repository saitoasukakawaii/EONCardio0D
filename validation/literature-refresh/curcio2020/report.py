"""Generate a portable, offline comparison from the audited evidence."""
import argparse
import json
from pathlib import Path

from audit_curcio import audit
from common import CHANNELS, LIMITS, MODES, read, series
from comparison import METHODS, TOL, bounds, points
from tables import HERE, columns, require
from transients import GRIDS


def scalar(value):
    if value == "":
        return None
    try:
        x = float(value)
        return int(x) if x.is_integer() else x
    except ValueError:
        return value


def pack(name):
    return [{k: scalar(v) for k, v in row.items()} for row in read(name+".csv")]


def select(data, *fields):
    return {k: data[k] for k in fields}


def make(exe, output):
    audit(exe)
    info = {k: pack(k) for k in ("axes", "markers", "curves", "costs", "bounds", "steps",
                                 "transients", "response", "sensitivity", "table4", "states")}
    info["tol"], info["limits"] = TOL, LIMITS
    info["params"] = [{k: float(v) for k, v in row.items()} for row in columns()]
    info["paths"] = {k: pack("paths_"+k) for k in CHANNELS}
    info["groups"] = []
    axes = {(r["subject"], r["channel"]): r for r in info["axes"]}
    for s, p in enumerate(info["params"], 1):
        runs = {mode: series(exe, s, mode) for mode in METHODS}
        nominal = series(exe, s, spacing="step")
        markers = read("markers.csv")
        rows = list(points(s, p, markers, axes, nominal))
        group = dict(curves={m: select(r, *CHANNELS) for m, r in runs.items()},
                     markers=rows, upper=[bounds(p, t)[1] for t in range(501)],
                     lower=[bounds(p, t)[0] for t in range(501)], probes={},
                     des=nominal["des"][0], ded=nominal["ded"][0])
        ref = pack(f"pressure_{s}")
        for mode in MODES:
            probe = [r for r in ref if r["mode"] == mode and r["part"] == "probes"]
            ref_rows = {k: [r[k] for r in probe] for k in ("minute", *LIMITS)}
            group["probes"][mode] = {"reference": ref_rows}
            for grid in GRIDS:
                a = series(exe, s, mode, grid, "probes")
                group["probes"][mode][str(grid)] = select(a, *LIMITS)
        info["groups"].append(group)
    payload = json.dumps(info, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    html = (HERE / "report.html").read_text(encoding="utf8")
    js = (HERE / "report.js").read_text(encoding="utf8")
    require(html.count("__STUDY__") == html.count("__SCRIPT__") == 1 and
            "</script" not in js.lower(), "template")
    with output.open("x", encoding="utf8", newline="\n") as f:
        f.write(html.replace("__SCRIPT__", js).replace("__STUDY__", payload))
    print(output, output.stat().st_size, "bytes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--exe", type=Path, required=True)
    args = p.parse_args()
    make(args.exe, args.output)
