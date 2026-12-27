"""Recompute coverage, tolerances and table scores from the saved generic runs."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import struct

from spec import BODY, HERE, SHA256
from source_spec import (COLUMNS, DRIFT, HISTORY, INPUT, INPUT_SHA, METRICS, PRINT, PUBLIC_COLUMNS,
                         REL, score_sheet, table)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def finite(values, n):
    return (len(values)==n and all(type(x) in (int, float) and math.isfinite(x) for x in values))


def grade(row, target, hr, key):
    values = row["values"]
    require(finite(values, 10) and row == dict(score_sheet(values,target), mean_ef=row["mean_ef"]), key)
    require(abs(values[0]-hr)<1e-9 and 0<values[3]<1 and 0<row["mean_ef"]<1, key)
    o2 = int(key[1])*BODY[key[0]][1]*.0035/values[1]
    require(abs(values[9]-o2)<1e-12, "Inconsistent derived oxygen extraction")
    return row["relative"], row["printed"]


def waveform(row, n):
    require(row["rows"]==n, "Wrong public window")
    for col in ("bias","rmse","max_abs","limits","exact"):
        require(finite(row[col],11), col)
    for i in range(11):
        require(abs(row["bias"][i])<=row["rmse"][i]+1e-12
                and 0<=row["rmse"][i]<=row["max_abs"][i]+1e-12
                and row["limits"][i]>=.001 and type(row["exact"][i]) is int and 0<=row["exact"][i]<=n,
                PUBLIC_COLUMNS[i])
    passed = sum(e<=limit for e,limit in zip(row["max_abs"],row["limits"]))
    require(passed==row["passed"], "Public score mismatch")
    return passed, sum(row["exact"]), n*11


def archive(row, limits):
    for field in ("max_abs", "peak_rows", "vs_dedicated"):
        require(finite(row[field],33) and min(row[field])>=0, field)
    require(all(type(v) is int and 1<=v<=12000 for v in row["peak_rows"]), "Invalid sample index")
    failed = [k for k,e,l in zip(COLUMNS,row["max_abs"],limits) if e>l]
    require(row["passed"]==33-len(failed), "Archived score mismatch")
    return failed


def check(path, complete=False):
    raw = INPUT.read_bytes().replace(b"\r\n", b"\n")
    inputs = json.loads(raw)
    report = json.loads(path.read_text(encoding="utf8"))
    require(sha256(raw).hexdigest()==report["input_sha256"]==INPUT_SHA, "Input digest mismatch")
    require(report["author_sha256"]==inputs["source_sha256"], "Published archive mismatch")
    cases, targets = report["cases"], table()
    require(cases.keys()==targets.keys()==inputs["cases"].keys(), "Incomplete case set")
    require(report["columns"]==COLUMNS and report["metrics"]==METRICS
            and report["public_columns"]==PUBLIC_COLUMNS, "Channel order")
    require(report["relative_limit"]==REL and report["print_half"]==PRINT and report["drift_limit_ml"]==DRIFT,
            "Invalid tolerances")
    def single(x):
        return struct.unpack("f",struct.pack("f",x))[0]
    dt = single(single(.001)/50)
    require((report["steps"],report["dt_s"],report["first"],report["stride"])==(600000,dt,49,50),
            "Time convention")
    saved = report["archived"]
    waves = report["public_sha256"] is not None
    require(not waves or report["public_sha256"]==SHA256, "Wrong public archive")
    require(not complete or (saved and waves), "Full evidence requires all three archives")
    modes = {"projected","full"}
    if waves:
        modes.update(["hr5","csv5"])
        if "pi" in report["totals"]:
            modes.add("pi")
    require(report["totals"].keys()==modes, "Unexpected comparison modes")
    receipts = {s:json.loads((HISTORY/f"receipt_{s}.json").read_text(encoding="utf8")) for s in BODY}
    for key, case in cases.items():
        target = case["target"]
        require(case["modes"].keys()==modes and target==targets[key], key)
        hr = inputs["cases"][key]["parameters"]["fc"]
        if saved:
            old = receipts[key[0]]["reports"][int(key[1])-1]
            require(old["numerical_pass"] and old["waveform_limits"]==case["limits"]
                    and old["MET"]==int(key[1]), "Changed historical reference")
            grade(case["author_program"],target,hr,key)
        if waves:
            grade(case["public"],target,hr,key)
    for mode in report["totals"]:
        total = dict(table_5pct=0, table_printed=0, max_drift_ml=0)
        original = mode in ("projected","full")
        if saved and original:
            total.update(archive_passed=0, archive_failed={})
        if waves and mode!="projected":
            total.update(public_passed=0,rounded_match=0,public_count=0)
        for key, case in cases.items():
            rec = case["modes"][mode]
            hr = inputs["cases"][key]["parameters"]["fc"]
            if not original:
                hr = float(format(hr, ".5g"))
            a,b = grade(rec["table"],case["target"],hr,key)
            total["table_5pct"] += a
            total["table_printed"] += b
            drift = rec["drift_ml"]
            require(0<=drift<=DRIFT and abs(rec["last_s"]-599999*dt)<2e-12 and
                    0<rec["initial_ml"]<math.inf, "Time or volume")
            require(0<=rec["negative_samples"]<=12000 and (rec["negative_samples"]>0)==(key=="B6"),
                    "Signed elastance coverage")
            total["max_drift_ml"] = max(total["max_drift_ml"],drift)
            if saved and original:
                failed = archive(rec["archive"],case["limits"])
                total["archive_passed"] += 33-len(failed)
                if failed:
                    total["archive_failed"][key] = failed
            if waves and mode!="projected":
                wave = rec["wave"]
                require(wave["limits"]==case["modes"]["full"]["wave"]["limits"], "Inconsistent public limits")
                p,r,n = waveform(wave,1+int(math.floor(240000/hr+.5)))
                total["public_passed"] += p
                total["rounded_match"] += r
                total["public_count"] += n
        require(total==report["totals"][mode], f"Recomputed totals differ in {mode}")
        if "public_count" in total:
            require(total["public_count"]==305492, "Public sample coverage")
        print(mode, {k:v for k,v in total.items() if k!="archive_failed"})
    if saved:
        require(report["totals"]["full"]["archive_passed"]==396,"Reference program comparison")
    if waves:
        require(report["totals"]["csv5"]["public_passed"]==132,"Public sample comparison")
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, nargs="?")
    args = parser.parse_args()
    check(args.report or HERE/"evidence/source.json", complete=args.report is None)
