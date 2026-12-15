"""Run one exported JSON job using an explicitly selected native executable.

A new directory is required. Exit 2 preserves an unconverged diagnostic
result, not a successful fit. A receipt is written last as the completion
marker. This is local execution, not a remote server or authenticity proof.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

JOB_LIMIT = 1024 * 1024
REPORT_LIMIT = 4 * 1024 * 1024
BACKENDS = {"native_adjoint", "eonopt_pattern", "eonopt_trust", "eonopt_matrix_free_trust"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def finite_float(value):
    x = float(value)
    require(math.isfinite(x), "nonfinite JSON number")
    return x


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=lambda x: finite_float(x), parse_float=finite_float)
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds parser limit") from exc


def bounded_read(path, cap):
    with path.open("rb") as stream:
        raw = stream.read(cap + 1)
    require(len(raw) <= cap, f"{path.name}: file exceeds byte limit")
    return raw


def write_atomic(path, raw):
    temp = path.with_name(path.name + ".tmp")
    with temp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


class NativeCancelled(Exception):
    """The caller explicitly requested cancellation before result publication."""


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise NativeCancelled("native job cancelled by user")


def controlled_process(command, cwd, stdout_path, stderr_path, timeout, cancel=None,
                       stdout_limit=REPORT_LIMIT, stderr_limit=REPORT_LIMIT):
    """Own and reap the direct native child; never signal a saved PID."""
    check_cancel(cancel)
    deadline = time.monotonic() + timeout
    with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
        with subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL,
                              stdout=stdout, stderr=stderr, shell=False) as proc:
            try:
                while True:
                    check_cancel(cancel)
                    require(stdout_path.stat().st_size <= stdout_limit
                            and stderr_path.stat().st_size <= stderr_limit,
                            "native output exceeds byte budget")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        code = proc.wait(timeout=min(0.1, remaining))
                        check_cancel(cancel)
                        require(stdout_path.stat().st_size <= stdout_limit
                                and stderr_path.stat().st_size <= stderr_limit,
                                "native output exceeds byte budget")
                        return code
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def bootstrap_options(value):
    require(isinstance(value, dict) and set(value) == {"sigma", "count", "seed", "workers"},
            "expected sigma, count, seed and workers")
    for key, upper, lower in (("workers", 16, 1), ("seed", 4294967295, 0), ("count", 2000, 100)):
        require(type(value[key]) is int and lower <= value[key] <= upper, "invalid bootstrap "+key)
    sigma = value["sigma"]
    require(type(sigma) in (float, int) and 0 < sigma <= sys.float_info.max, "invalid bootstrap sigma")
    return {**value, "sigma": float(sigma)}


def check_bootstrap(result, options, code):
    b = result.get("bootstrap")
    require(isinstance(b, dict) and b.get("method") == "parametric_percentile_z"
            and b.get("requested") == options["count"] and b.get("sigma") == options["sigma"]
            and b.get("seed") == options["seed"] and isinstance(b.get("samples"), list),
            "bootstrap identity mismatch")
    n = len(b["samples"])
    if code == 0:
        require(b.get("status") == "complete" and n == options["count"]
                and isinstance(b.get("intervals"), list) and b["intervals"],
                "incomplete bootstrap result")
    else:
        require(b.get("intervals") is None and (
            (b.get("status") == "baseline_unavailable" and n == 0) or
            (b.get("status") == "refit_failed" and result["converged"] and n < options["count"])),
            "invalid bootstrap failure status")


def run_job(exe, source, output, timeout, cancel=None, *, bootstrap=None, expected_exe=None):
    exe = exe.resolve(strict=True)
    require(exe.is_file(), "native executable must be a file")
    require(1 <= timeout <= 3600, "timeout must be 1–3600 seconds")
    raw = bounded_read(source, JOB_LIMIT)
    job = decode(raw)
    require(isinstance(job, dict) and type(job.get("schema_version")) is int
            and job["schema_version"] == 1, "invalid job schema")
    backend = job.get("backend", "native_adjoint")
    require(isinstance(backend, str) and backend in BACKENDS, "unknown backend")
    output = output.resolve()
    output.mkdir(exist_ok=False)
    start = time.monotonic()
    receipt = {"schema_version": 1, "job_sha256": digest(raw), "backend": backend,
               "status": "failed", "exit_code": None, "result_sha256": None,
               "executable_sha256": None, "capabilities": None}
    try:
        receipt["executable_sha256"] = file_digest(exe)
        if bootstrap is not None:
            bootstrap = bootstrap_options(bootstrap)
            receipt["bootstrap"] = bootstrap
            require(receipt["executable_sha256"] == expected_exe, "bootstrap executable changed")
        write_atomic(output / "job.json", raw)
        cap_path = output / "capabilities.stdout"
        cap_code = controlled_process([str(exe), "--capabilities"], output, cap_path,
                                      output / "capabilities.stderr.log", min(timeout, 30),
                                      cancel, stdout_limit=65536)
        require(cap_code == 0, "native capability probe failed")
        caps = decode(bounded_read(cap_path, 65536))
        require(isinstance(caps, dict) and caps.get("schema_version") == 1
                and isinstance(caps.get("backends"), dict)
                and caps["backends"].get(backend) is True, "requested backend is not available")
        receipt["capabilities"] = caps
        command = [str(exe), str(output / "job.json")]
        if bootstrap is not None:
            cache = output.parent / "blocks"
            require(not cache.is_symlink(), "invalid checkpoint directory")
            command = [str(exe), "--bootstrap", str(output / "job.json"),
                       repr(bootstrap["sigma"]), str(bootstrap["count"]), str(bootstrap["seed"]),
                       str(bootstrap["workers"]), "../blocks"]
        code = controlled_process(command, output,
                                  output / "native.stdout.tmp", output / "native.stderr.log",
                                  timeout, cancel)
        receipt["exit_code"] = code
        if code not in (0, 2):
            detail = bounded_read(output / "native.stderr.log", REPORT_LIMIT).decode("utf8", "replace")
            raise ValueError("native execution failed: "+detail[-512:].strip())
        data = bounded_read(output / "native.stdout.tmp", REPORT_LIMIT)
        result = decode(data)
        require(isinstance(result, dict) and result.get("schema_version") == 1
                and result.get("backend") == backend and type(result.get("converged")) is bool
                and (result["converged"] == (code == 0) or (bootstrap is not None and code == 2))
                and (result.get("status") == "converged") == result["converged"],
                "native exit/report mismatch")
        if bootstrap is not None:
            check_bootstrap(result, bootstrap, code)
            if code == 2:
                receipt["error"] = result["bootstrap"]["status"]
        require(file_digest(exe) == receipt["executable_sha256"]
                and digest(bounded_read(output / "job.json", JOB_LIMIT)) == receipt["job_sha256"],
                "executable or staged input changed during execution")
        check_cancel(cancel)
        write_atomic(output / "result.json", data)
        receipt["result_sha256"] = digest(data)
        receipt["status"] = "converged" if code == 0 else "unconverged"
    except NativeCancelled as exc:
        receipt["status"] = "cancelled"
        receipt["error"] = str(exc)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        receipt["error"] = str(exc)
    finally:
        (output / "native.stdout.tmp").unlink(missing_ok=True)
        receipt["elapsed_s"] = time.monotonic() - start
        write_atomic(output / "receipt.json", (json.dumps(receipt, indent=2, allow_nan=False) + "\n").encode())
    return 0 if receipt["status"] == "converged" else 2 if receipt["status"] == "unconverged" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        return run_job(args.exe, args.job, args.out, args.timeout)
    except (OSError, ValueError, TypeError) as exc:
        print(f"phase inverse launch: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
