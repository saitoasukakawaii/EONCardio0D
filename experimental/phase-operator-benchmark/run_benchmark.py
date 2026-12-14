"""Fresh-process, three-way benchmark for cached phase observation operators."""
import argparse
import hashlib
import itertools
import json
import math
import platform
import statistics
import subprocess
import sys
from pathlib import Path

MODES = ("explicit_adjoint", "explicit_forward", "matrix_free")
PARAMETERS = (4, 15, 64)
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


def validate_result(result, mode, scheme, rows, parameters, actions):
    if (result.get("schema_version"), result.get("mode"), result.get("scheme"),
        result.get("rows"), result.get("parameters"), result.get("actions"),
        result.get("nodes")) != (2, mode, scheme, rows, parameters, actions,
                                 3 if parameters <= 15 else 13):
        raise ValueError("Benchmark result identity mismatch")
    for key in METRICS:
        v = result[key]
        if key == "peak_process_rss_bytes" and v is None:
            continue
        if not nonnegative(v):
            raise ValueError(f"Invalid {key}")
    expected = rows * parameters * 8 if mode != "matrix_free" else 0
    if result["jacobian_payload_bytes"] != expected:
        raise ValueError("Unexpected explicit Jacobian payload")
    vector(result["warmup"], parameters)
    if not isinstance(result["outputs"], list) or len(result["outputs"]) != actions:
        raise ValueError("Unexpected action count")
    for output in result["outputs"]:
        vector(output, parameters)
    return result


def run_one(exe, mode, scheme, rows, parameters, actions, timeout):
    proc = subprocess.run([str(exe), mode, scheme, str(rows), str(parameters), str(actions)],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, check=False)
    if proc.returncode:
        raise RuntimeError(f"{mode}/{scheme}/{rows}/{parameters} failed: {proc.stderr.strip()}")
    return validate_result(json.loads(proc.stdout), mode, scheme, rows, parameters, actions)


def compare(reference, candidate):
    a = [reference["warmup"], *reference["outputs"]]
    b = [candidate["warmup"], *candidate["outputs"]]
    if len(a) != len(b):
        raise ValueError("Action layout mismatch")
    maximum = 0.0
    for av, bv in zip(a, b):
        if len(av) != len(bv):
            raise ValueError("Action vector shape mismatch")
        for x, y in zip(av, bv):
            error = abs(x-y)
            maximum = max(maximum, error)
            if error > 2e-9 * (1.0 + max(abs(x), abs(y))):
                raise ValueError(f"Curvature action mismatch: {x} vs {y}")
    return maximum


def summarize(records, actions):
    result = {}
    for key in METRICS:
        values = [record[key] for record in records]
        if all(v is not None for v in values):
            result[key] = statistics.median(values)
        elif all(v is None for v in values):
            result[key] = None
        else:
            raise ValueError(f"Inconsistent availability: {key}")
    result["setup_and_assembly_ms"] = statistics.median(
        record["setup_ms"] + record["assembly_ms"] for record in records)
    result["action_mean_ms"] = result["action_total_ms"] / actions
    result["total_ms"] = statistics.median(
        record["setup_ms"] + record["assembly_ms"] + record["action_total_ms"]
        for record in records)
    return result


def cost_model(explicit, matrix_free):
    # T_exp(N)=setup_exp+N*action_exp and likewise for matrix-free.
    # Positive crossings are estimates, not measured crossover runs.
    fixed_difference = explicit["setup_and_assembly_ms"] - matrix_free["setup_and_assembly_ms"]
    per_action_saving = matrix_free["action_mean_ms"] - explicit["action_mean_ms"]
    crossing = fixed_difference / per_action_saving if per_action_saving != 0 else None
    return {
        "explicit_over_matrix_free_total_ratio":
            explicit["total_ms"] / matrix_free["total_ms"] if matrix_free["total_ms"] > 0 else None,
        "estimated_equal_cost_actions":
            crossing if crossing is not None and math.isfinite(crossing) and crossing > 0 else None,
        "explicit_fixed_cost_minus_matrix_free_ms": fixed_difference,
        "matrix_free_per_action_minus_explicit_ms": per_action_saving,
    }


def scenario(exe, scheme, rows, parameters, actions, replicates, timeout,
             include_action_vectors=False):
    samples = {mode: [] for mode in MODES}
    max_error = 0.0
    for i in range(replicates):
        # Rotate all three orders and reverse alternate cycles. Each mode
        # occupies each execution position once in every three replicates.
        offset = i % len(MODES)
        order = MODES[offset:] + MODES[:offset]
        if (i // len(MODES)) % 2:
            order = tuple(reversed(order))
        batch = {mode: run_one(exe, mode, scheme, rows, parameters, actions, timeout)
                 for mode in order}
        for a, b in itertools.combinations(MODES, 2):
            max_error = max(max_error, compare(batch[a], batch[b]))
        for mode in MODES:
            if samples[mode]:
                max_error = max(max_error, compare(samples[mode][0], batch[mode]))
            samples[mode].append(batch[mode])
    medians = {mode: summarize(records, actions) for mode, records in samples.items()}
    result = {
        "scheme": scheme, "rows": rows, "parameters": parameters,
        "nodes": 3 if parameters <= 15 else 13,
        "max_action_difference": max_error,
        "median": medians,
        "cost_comparison": {mode: cost_model(medians[mode], medians["matrix_free"])
                            for mode in MODES if mode != "matrix_free"},
        "replicate_metrics": {mode: [
            {key: result[key] for key in METRICS} for result in records]
            for mode, records in samples.items()},
    }
    if include_action_vectors:
        result["replicate_action_vectors"] = {mode: [
            {"warmup": record["warmup"], "outputs": record["outputs"]}
            for record in records] for mode, records in samples.items()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--rows", nargs="+", type=int, default=[100, 256, 1024, 4096])
    parser.add_argument("--parameters", nargs="+", type=int, default=[4], choices=PARAMETERS)
    parser.add_argument("--actions", type=int, default=20)
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--include-action-vectors", action="store_true",
                        help="Retain bounded raw action vectors for independent numerical checking")
    parser.add_argument("--timeout", type=int, default=300,
                        help="Timeout in seconds per fresh process")
    args = parser.parse_args()
    exe = args.executable.resolve(strict=True)
    if (not exe.is_file() or not 1 <= args.actions <= 2000
            or not 1 <= args.replicates <= 20 or not 1 <= args.timeout <= 3600
            or len(set(args.rows)) != len(args.rows)
            or len(set(args.parameters)) != len(args.parameters)
            or any(not 1 <= n <= 4096 for n in args.rows)):
        parser.error("Invalid executable, row sizes or work budget")
    if 6 * len(args.rows) * len(args.parameters) * args.replicates > 320:
        parser.error("Too many fresh processes")
    vector_values = (6 * len(args.rows) * sum(args.parameters) * args.replicates
                     * (args.actions + 1))
    if args.include_action_vectors and vector_values > 200000:
        parser.error("Too many raw action-vector values; use a smaller campaign")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    report = {"schema_version": 2, "executable_sha256": digest,
              "platform": platform.platform(), "machine": platform.machine(),
              "actions": args.actions, "replicates": args.replicates,
              "action_vectors_retained": args.include_action_vectors,
              "scenarios": []}
    for scheme in ("be", "trapezoidal"):
        for parameters in args.parameters:
            for rows in args.rows:
                report["scenarios"].append(
                    scenario(exe, scheme, rows, parameters, args.actions,
                             args.replicates, args.timeout, args.include_action_vectors))
    if hashlib.sha256(exe.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Benchmark executable changed during campaign")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"benchmark: {error}", file=sys.stderr)
        sys.exit(1)
