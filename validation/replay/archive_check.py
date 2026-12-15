"""Read-only regression check against the pre-archive paper and VAL decisions."""
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "val"))
import accept

FIELDS = ("scope", "case", "metric", "value", "lower", "upper", "status")
SNAPSHOT = HERE / "archive.csv"


def record(scope, case, metric, value, lower, upper):
    x, lo, hi = map(float, (value, lower, upper))
    if not all(map(math.isfinite, (x, lo, hi))) or lo > hi:
        raise ValueError(f"Invalid interval or value: {scope}/{case}/{metric}")
    return dict(zip(FIELDS, (scope, case, metric, x, lo, hi, "PASS" if lo <= x <= hi else "FAIL")))


def index(rows):
    result = {}
    for row in rows:
        if set(row) != set(FIELDS):
            raise ValueError("Unexpected archive schema")
        key = tuple(row[k] for k in FIELDS[:3])
        if key in result or not all(key):
            raise ValueError(f"Duplicate or empty key: {key}")
        item = record(*key, row["value"], row["lower"], row["upper"])
        if item["status"] != row["status"] or (key[0] == "numerical" and item["status"] != "PASS"):
            raise ValueError(f"Invalid verdict or numerical failure: {key}")
        result[key] = item
    if not result:
        raise ValueError("Empty archive")
    return result


def compare(expected, actual):
    before, after = index(expected), index(actual)
    changes = []
    for key in sorted(before.keys() | after.keys()):
        a, b = before.get(key), after.get(key)
        if not a or not b or a["status"] != b["status"] or any(
                a[k] != b[k] for k in ("lower", "upper")) or not math.isclose(
                    a["value"], b["value"], rel_tol=1e-12, abs_tol=1e-14):
            changes.append(f"{key}: {a} -> {b}")
    if changes:
        raise ValueError("Archive review required:\n" + "\n".join(changes))
    return Counter((r["scope"], r["status"]) for r in after.values())


def val(rows):
    for r in rows:
        yield dict(scope=r["group"], **{k: r[k] for k in FIELDS[1:]})


def current():
    evidence = HERE.parent / "val/evidence"
    fresh = list(val(accept.evaluate(evidence)))
    compare(val(accept.rows(evidence / "acceptance.csv")), fresh)
    yield from fresh
    for r in accept.rows(HERE / "ks2006b/targets.csv"):
        yield record("KS2006b", r["case"], r["metric"], r["abs_diff"], 0, r["limit"])
    for r in accept.rows(HERE / "arteries/summary.csv"):
        if not r["case"].startswith("source_"):
            yield record("R6", r["case"], r["metric"], abs(float(r["delta"])), 0, r["limit"])
    for r in accept.rows(HERE / "af/comparison.csv"):
        for stat, limit in (("mean_pct", 5), ("sd_pct", 20)):
            yield record("AF", r["mode"], r["metric"]+"."+stat, r[stat], -limit, limit)
    for r in accept.rows(HERE / "mynard2012/observed.csv"):
        yield record("Fig4", r["case"], "mae_over_amax", r["mae_over_amax"], 0, .05)
    for path, metric, limit in (("sharma-sinus/cross.csv", "match", 1),
                                ("sharma-joint/scores.csv", "MV_pct", 10)):
        original, = [r for r in accept.rows(HERE / path) if r["case"] == "original"]
        yield record("Sharma", "original", metric, original[metric], int(metric == "match"), limit)


if __name__ == "__main__":
    counts = compare(accept.rows(SNAPSHOT), current())
    for scope in sorted({k for k, status in counts}):
        print(scope, "PASS", counts[scope, "PASS"], "FAIL", counts[scope, "FAIL"])
    print("Archive unchanged. Historical failures remain unresolved.")
