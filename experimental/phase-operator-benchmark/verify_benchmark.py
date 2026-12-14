"""Independently check retained benchmark evidence without invoking a solver."""
import argparse
import hashlib
import itertools
import json
import math
import statistics
import sys
from pathlib import Path

MODES = ("explicit_adjoint", "explicit_forward", "matrix_free")
METRICS = ("setup_ms", "assembly_ms", "action_total_ms",
           "jacobian_payload_bytes", "peak_process_rss_bytes")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def numeric(x):
    return type(x) in (int, float) and math.isfinite(x)


def equal(a, b, name):
    if b is None:
        require(a is None, f"{name}: expected null")
    else:
        require(numeric(a) and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-15),
                f"{name}: inconsistent derived value")


def actions(record, n, count):
    require(isinstance(record["outputs"], list) and len(record["outputs"]) == count,
            "Invalid action count")
    result = [record["warmup"], *record["outputs"]]
    require(all(isinstance(v, list) and len(v) == n and all(numeric(x) for x in v)
                for v in result), "Invalid retained action vector")
    return result


def difference(a, b):
    largest = 0.0
    for va, vb in zip(a, b):
        for x, y in zip(va, vb):
            err = abs(x-y)
            require(err <= 2e-9*(1+max(abs(x), abs(y))), "Independent action mismatch")
            largest = max(largest, err)
    return largest


def verify(report, exe=None, expected_scenarios=None):
    require(report["schema_version"] == 2 and report["action_vectors_retained"] is True,
            "Expected schema 2 with retained action vectors")
    sha = report["executable_sha256"]
    require(isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha),
            "Invalid executable digest")
    if exe is not None:
        require(hashlib.sha256(exe.read_bytes()).hexdigest() == sha, "Executable digest mismatch")
    count, repeats = report["actions"], report["replicates"]
    require(type(count) is int and 1 <= count <= 2000 and
            type(repeats) is int and 1 <= repeats <= 20, "Invalid report counts")
    seen = set()
    global_error = 0.0
    vector_values = 0
    require(isinstance(report["scenarios"], list) and report["scenarios"],
            "Missing scenarios")
    for scenario in report["scenarios"]:
        scheme, rows, n = (scenario[k] for k in ("scheme", "rows", "parameters"))
        key = scheme, rows, n
        require(scheme in ("be", "trapezoidal") and type(rows) is int and 1 <= rows <= 4096
                and type(n) is int and n in (4, 15, 64) and
                scenario["nodes"] == (3 if n <= 15 else 13) and key not in seen,
                "Invalid or duplicate scenario")
        seen.add(key)
        vector_values += 3*repeats*(count+1)*n
        require(vector_values <= 200000, "Raw vector budget exceeded")
        evidence, timings = scenario["replicate_action_vectors"], scenario["replicate_metrics"]
        require(set(evidence) == set(timings) == set(scenario["median"]) == set(MODES),
                "Missing comparison mode")
        vectors = {}
        summaries = {}
        for mode in MODES:
            require(len(evidence[mode]) == len(timings[mode]) == repeats,
                    "Wrong replicate count")
            vectors[mode] = [actions(record, n, count) for record in evidence[mode]]
            records = timings[mode]
            for record in records:
                require(all(numeric(record[k]) and record[k] >= 0 for k in METRICS[:-1]),
                        "Invalid timing/payload metric")
                rss = record[METRICS[-1]]
                require(rss is None or numeric(rss) and rss >= 0, "Invalid peak RSS")
                require(record["jacobian_payload_bytes"] == (0 if mode == "matrix_free" else rows*n*8),
                        "Invalid Jacobian payload")
            summary = {}
            for k in METRICS:
                values = [record[k] for record in records]
                if all(v is None for v in values):
                    summary[k] = None
                else:
                    require(all(v is not None for v in values), "Mixed metric availability")
                    summary[k] = statistics.median(values)
            summary["setup_and_assembly_ms"] = statistics.median(
                t["setup_ms"]+t["assembly_ms"] for t in records)
            summary["action_mean_ms"] = summary["action_total_ms"]/count
            summary["total_ms"] = statistics.median(
                t["setup_ms"]+t["assembly_ms"]+t["action_total_ms"] for t in records)
            for k, value in summary.items():
                equal(scenario["median"][mode][k], value, f"{mode}/{k}")
            summaries[mode] = summary

        maximum = 0.0
        for i in range(repeats):
            for a, b in itertools.combinations(MODES, 2):
                maximum = max(maximum, difference(vectors[a][i], vectors[b][i]))
            if i:
                for mode in MODES:
                    maximum = max(maximum, difference(vectors[mode][0], vectors[mode][i]))
        equal(scenario["max_action_difference"], maximum, "Maximum action difference")
        global_error = max(global_error, maximum)
        require(set(scenario["cost_comparison"]) == set(MODES[:-1]), "Missing cost comparison")
        mf = summaries["matrix_free"]
        for mode in MODES[:-1]:
            explicit = summaries[mode]
            fixed = explicit["setup_and_assembly_ms"]-mf["setup_and_assembly_ms"]
            saving = mf["action_mean_ms"]-explicit["action_mean_ms"]
            crossing = fixed/saving if saving else None
            if crossing is not None and (not math.isfinite(crossing) or crossing <= 0):
                crossing = None
            expected = {
                "explicit_over_matrix_free_total_ratio":
                    explicit["total_ms"]/mf["total_ms"] if mf["total_ms"] else None,
                "estimated_equal_cost_actions": crossing,
                "explicit_fixed_cost_minus_matrix_free_ms": fixed,
                "matrix_free_per_action_minus_explicit_ms": saving,
            }
            for k, value in expected.items():
                equal(scenario["cost_comparison"][mode][k], value, f"{mode}/{k}")
    if expected_scenarios is not None:
        require(seen == expected_scenarios, "Incomplete requested benchmark campaign")
    require(len(seen)*3*repeats <= 320, "Process budget exceeded")
    return {"schema_version": 1, "scenarios": len(seen), "raw_vector_values": vector_values,
            "max_action_difference": global_error, "binary_digest_checked": exe is not None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--rows", nargs="+", type=int)
    parser.add_argument("--parameters", nargs="+", type=int)
    parser.add_argument("--actions", type=int)
    parser.add_argument("--replicates", type=int)
    args = parser.parse_args()
    require(args.report.stat().st_size <= 16*1024*1024, "Report exceeds 16 MiB")
    report = json.loads(args.report.read_text(encoding="utf-8"))
    expected = None
    require((args.rows is None) == (args.parameters is None),
            "Rows and parameters must be supplied together")
    if args.rows is not None:
        expected = set(itertools.product(("be", "trapezoidal"), args.rows, args.parameters))
    if args.actions is not None:
        require(report["actions"] == args.actions, "Unexpected timed action count")
    if args.replicates is not None:
        require(report["replicates"] == args.replicates, "Unexpected replicate count")
    print(json.dumps(verify(report, args.executable, expected), allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        print(f"verify benchmark: {error}", file=sys.stderr)
        sys.exit(1)
