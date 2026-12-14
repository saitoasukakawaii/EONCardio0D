"""Fresh-process, paired benchmark for the shared phase observation operator."""
import argparse
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
from pathlib import Path

METRICS = ("setup_ms", "assembly_ms", "action_total_ms",
           "jacobian_payload_bytes", "peak_process_rss_bytes")


def nonnegative(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def vector(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError("Invalid benchmark vector shape")
    if not all(type(v) in (int, float) and math.isfinite(v) for v in value):
        raise ValueError("Nonfinite benchmark vector")
    return value


def run_one(exe, mode, scheme, rows, actions, timeout):
    proc = subprocess.run([str(exe), mode, scheme, str(rows), str(actions)],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, check=False)
    if proc.returncode:
        raise RuntimeError(f"{mode}/{scheme}/{rows} failed: {proc.stderr.strip()}")
    result = json.loads(proc.stdout)
    if (result.get("schema_version"), result.get("mode"), result.get("scheme"),
        result.get("rows"), result.get("parameters"), result.get("actions")) != (
            1, mode, scheme, rows, 4, actions):
        raise ValueError("Benchmark result identity mismatch")
    for key in METRICS:
        v = result[key]
        if key == "peak_process_rss_bytes" and v is None:
            continue
        if not nonnegative(v):
            raise ValueError(f"Invalid {key}")
    expected = rows * 4 * 8 if mode == "explicit" else 0
    if result["jacobian_payload_bytes"] != expected:
        raise ValueError("Unexpected explicit Jacobian payload")
    vector(result["warmup"], 4)
    if not isinstance(result["outputs"], list) or len(result["outputs"]) != actions:
        raise ValueError("Unexpected action count")
    for output in result["outputs"]:
        vector(output, 4)
    return result


def compare(reference, candidate):
    a = [reference["warmup"], *reference["outputs"]]
    b = [candidate["warmup"], *candidate["outputs"]]
    if len(a) != len(b):
        raise ValueError("Action layout mismatch")
    maximum = 0.0
    for av, bv in zip(a, b):
        for x, y in zip(av, bv):
            error = abs(x-y)
            maximum = max(maximum, error)
            if error > 2e-9 * (1.0 + max(abs(x), abs(y))):
                raise ValueError(f"Curvature action mismatch: {x} vs {y}")
    return maximum


def summarize(records):
    result = {}
    for key in METRICS:
        values = [record[key] for record in records]
        if all(v is not None for v in values):
            result[key] = statistics.median(values)
        elif all(v is None for v in values):
            result[key] = None
        else:
            raise ValueError(f"Inconsistent availability: {key}")
    result["total_ms"] = statistics.median(
        record["setup_ms"] + record["assembly_ms"] + record["action_total_ms"]
        for record in records)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--rows", nargs="+", type=int, default=[100, 256, 1024, 4096])
    parser.add_argument("--actions", type=int, default=20)
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=300,
                        help="Timeout in seconds per fresh process")
    args = parser.parse_args()
    exe = args.executable.resolve(strict=True)
    if (not exe.is_file() or not 1 <= args.actions <= 2000
            or not 1 <= args.replicates <= 20 or not 1 <= args.timeout <= 3600
            or len(set(args.rows)) != len(args.rows)
            or any(not 1 <= n <= 4096 for n in args.rows)):
        parser.error("Invalid executable, row sizes or work budget")
    if 4 * len(args.rows) * args.replicates > 320:
        parser.error("Too many fresh processes")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    report = {"schema_version": 1, "executable_sha256": digest,
              "platform": platform.platform(), "machine": platform.machine(),
              "actions": args.actions, "replicates": args.replicates,
              "scenarios": []}
    for scheme in ("be", "trapezoidal"):
        for rows in args.rows:
            samples = {"explicit": [], "matrix_free": []}
            max_error = 0.0
            for i in range(args.replicates):
                # Alternate execution order to reduce systematic warm-system bias.
                order = ("explicit", "matrix_free") if i % 2 == 0 else ("matrix_free", "explicit")
                pair = {mode: run_one(exe, mode, scheme, rows, args.actions, args.timeout)
                        for mode in order}
                max_error = max(max_error, compare(pair["explicit"], pair["matrix_free"]))
                if samples["explicit"]:
                    max_error = max(max_error,
                                    compare(samples["explicit"][0], pair["explicit"]),
                                    compare(samples["matrix_free"][0], pair["matrix_free"]))
                for mode in samples:
                    samples[mode].append(pair[mode])
            explicit = summarize(samples["explicit"])
            mf = summarize(samples["matrix_free"])
            report["scenarios"].append({
                "scheme": scheme, "rows": rows, "parameters": 4,
                "max_action_difference": max_error,
                "median": {"explicit": explicit, "matrix_free": mf},
                "explicit_over_matrix_free_total_ratio":
                    explicit["total_ms"] / mf["total_ms"] if mf["total_ms"] > 0 else None,
                "replicate_metrics": {mode: [
                    {key: result[key] for key in METRICS} for result in records]
                    for mode, records in samples.items()},
            })
    if hashlib.sha256(exe.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Benchmark executable changed during campaign")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"benchmark: {error}", file=sys.stderr)
        sys.exit(1)
