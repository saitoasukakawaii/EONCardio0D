"""Two short HTTP native cases, with original responses and candidate binding.

Only the Python standard library is required. HTTP does not expose process exit
codes or raw CLI stdout; the receipt states the API-implied exit semantics.
"""
import argparse
import csv
import hashlib
from http.client import HTTPConnection
import io
import json
import math
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

LIMIT = 2 * 1024 * 1024
RAW_FILES = {"zero-d/capability.json", "zero-d/input.json", "zero-d/response.json", "zero-d/waveform.csv",
             "transient/capability.json", "transient/input.json", "transient/response.json",
             "transient/waveform.csv", "transient/events.csv"}
PINS = {"gui_cardio0d", "coupling", "coupled_cardio0d", "coupled_cardio1d"}
PLATFORMS = {"linux-x86_64-ubuntu-24.04", "windows-x64"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(raw):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result
    def invalid(value):
        raise ValueError("nonfinite JSON value: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def read(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "nonregular standalone evidence file")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "standalone evidence exceeds byte budget")
    return raw


def identity(path):
    raw = read(path)
    return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def file_identity(value):
    require(isinstance(value, dict) and set(value) == {"sha256", "bytes"} and
            type(value["bytes"]) is int and value["bytes"] > 0 and isinstance(value["sha256"], str) and
            re.fullmatch("[0-9a-f]{64}", value["sha256"]), "invalid standalone identity")
    return value


def zero_d_input():
    # Existing verified/vascular/R_steadyPressure topology and numerical values.
    # Two identical beats of eight steps suffice for this steady algebraic case.
    return {"config": {"hr": 60, "integrator": "backward_euler", "steps_per_cycle": 8,
            "min_cycles": 2, "max_cycles": 2, "stable_cycles": 1, "tol": 1e-8,
            "modules": [{"type": "Junction", "name": "In0", "Qsource": 5},
                        {"type": "Pressure", "name": "Distal0", "P": 1000},
                        {"type": "R", "name": "branch0_seg0", "from": "In0", "to": "Distal0", "R": 100}]}}


def transient_input():
    # The existing experimental/transient-api/cases/rc.yaml, without a solver change.
    return {"case": {"schema_version": 1, "backend": "hybrid_bdf", "duration_s": 1, "sample_hz": 128,
            "controls": {"adaptive": True, "relative": 1e-6, "absolute_factor": 1e-8,
                         "initial_dt": .001, "max_dt": .01},
            "model": {"hr": 60, "modules": [{"type": "Pressure", "name": "S", "P": 10},
                {"type": "C", "name": "A", "C": 2, "Vinit": 1},
                {"type": "R", "name": "feed", "from": "S", "to": "A", "R": 3}]}}}


def result_path(path, suffix):
    require(isinstance(path, str) and re.fullmatch(r"/api/results/[0-9a-f]{32}" + re.escape(suffix), path),
            "unexpected standalone result URL")
    return path


def numeric_csv(raw, time_column, count):
    reader = csv.reader(io.StringIO(raw.decode("utf-8")))
    names = next(reader, [])
    require(names and names[0] == time_column and len(names) == len(set(names)), "invalid standalone CSV columns")
    rows = []
    for row in reader:
        require(len(row) == len(names) and len(rows) < count, "incorrect standalone CSV dimensions")
        values = [float(value) for value in row]
        require(all(math.isfinite(value) for value in values), "nonfinite standalone CSV value")
        rows.append(dict(zip(names, values)))
    require(len(rows) == count, "incomplete standalone CSV")
    return names, rows


def check_series(response, names, rows):
    series = response.get("series")
    require(isinstance(series, dict) and set(series) == set(names) and all(
        series[name] == [row[name] for row in rows] for name in names), "HTTP series differs from original CSV")


def analyze(directory):
    directory = Path(directory)
    require(parse(read(directory / "zero-d/input.json")) == zero_d_input(), "wrong zero-D smoke input")
    require(parse(read(directory / "transient/input.json")) == transient_input(), "wrong transient smoke input")
    require(parse(read(directory / "zero-d/capability.json")).get("solver") is True,
            "standalone zero-D solver unavailable")
    require(parse(read(directory / "transient/capability.json")).get("available") is True,
            "standalone transient solver unavailable")
    zero = parse(read(directory / "zero-d/response.json"))
    summary = zero["summary"]
    require(type(summary.get("converged")) is bool, "missing periodic convergence status")
    require(summary["converged"], "zero-D completed without convergence; HTTP contract implies native exit 2")
    require(summary.get("integrator") == "backward_euler" and summary.get("cycles") == 2 and
            summary.get("required_stable_cycles") == 1 and summary.get("stable_cycles", 0) >= 1 and
            summary.get("dt_s") == .125, "unexpected zero-D execution or convergence metadata")
    zero_url = result_path(zero.get("csv"), ".csv")
    names, rows = numeric_csv(read(directory / "zero-d/waveform.csv"), "phase_s", 8)
    require({"P_In0", "P_Distal0", "Q_branch0_seg0"} <= set(names), "missing zero-D analytic channels")
    require(all(abs(row["phase_s"] - (i + 1) / 8) <= 1e-12 for i, row in enumerate(rows)), "incorrect zero-D phase grid")
    pressure_error = max(max(abs(row["P_In0"] - 1500), abs(row["P_Distal0"] - 1000)) for row in rows)
    flow_error = max(abs(row["Q_branch0_seg0"] - 5) for row in rows)
    require(pressure_error < 1e-8 and flow_error < 1e-12, "zero-D analytic pressure/flow check failed")
    require(type(summary.get("volume_max_drift_ml")) in (int, float) and
            0 <= summary["volume_max_drift_ml"] < 1e-7, "zero-D balance check failed")
    check_series(zero, names, rows)

    transient = parse(read(directory / "transient/response.json"))
    ts = transient["summary"]
    require(ts.get("schema_version") == 1 and ts.get("backend") == "hybrid_bdf" and
            ts.get("status") == "completed_transient" and "converged" not in ts and
            ts.get("time_basis") == "absolute_seconds" and ts.get("initial_sample_included") is True and
            ts.get("duration_s") == 1 and type(ts.get("accepted_steps")) is int and ts["accepted_steps"] > 0,
            "transient completion must not claim periodic convergence")
    wave_url = result_path(transient.get("csv"), "-waveform.csv")
    events_url = result_path(transient.get("event_csv"), "-events.csv")
    require(wave_url.removesuffix("-waveform.csv") == events_url.removesuffix("-events.csv"), "transient download identity mismatch")
    names, rows = numeric_csv(read(directory / "transient/waveform.csv"), "time_s", 129)
    require({"V_A", "balance_residual_ml"} <= set(names) and
            [channel["name"] for channel in ts["channels"]] == names, "transient channels differ")
    require(all(abs(row["time_s"] - i / 128) <= 1e-10 for i, row in enumerate(rows)), "incorrect transient absolute time grid")
    volume_error = max(abs(row["V_A"] - (20 - 19 * math.exp(-row["time_s"] / 6))) for row in rows)
    balance_error = max(abs(row["balance_residual_ml"]) for row in rows)
    require(volume_error < .001 and balance_error < 1e-7 and
            type(ts.get("max_balance_error_ml")) in (int, float) and 0 <= ts["max_balance_error_ml"] < 1e-7,
            "transient RC analytic or volume balance check failed")
    check_series(transient, names, rows)
    reader = csv.reader(io.StringIO(read(directory / "transient/events.csv").decode("utf-8")))
    require(next(reader, []) == ["time_s", "subject", "kind"], "invalid transient event header")
    events, previous = [], -1.
    for row in reader:
        require(len(row) == 3 and row[1] and row[2], "invalid transient event")
        time = float(row[0])
        require(math.isfinite(time) and 0 <= time <= 1 + 1e-10 and time >= previous - 1e-12, "invalid transient event time")
        events.append({"time_s": time, "subject": row[1], "kind": row[2]})
        previous = time
    require(type(ts.get("event_count")) is int and len(events) == ts["event_count"] and
            transient.get("event_preview") == events[:500], "transient event inventory differs")
    return {"zero_d": {"completed": True, "periodic_converged": True, "cycles": 2, "samples": 8,
                       "max_pressure_error_native_units": pressure_error, "max_flow_error_native_units": flow_error,
                       "native_exit_code_observed": None, "api_implied_native_exit_code": 0},
            "transient": {"completed": True, "periodic_converged": None, "samples": 129,
                          "accepted_steps": ts["accepted_steps"], "event_count": len(events),
                          "max_volume_error_ml": volume_error, "max_balance_error_ml": balance_error,
                          "native_exit_code_observed": None, "api_implied_native_exit_code": 0},
            "result_paths": {"zero_d": zero_url, "transient_waveform": wave_url, "transient_events": events_url}}


def same_metrics(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(same_metrics(a[key], b[key]) for key in a)
    if type(a) is float and type(b) in (int, float):
        return math.isfinite(b) and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
    return type(a) is type(b) and a == b


def run_http_smoke(base_url, output_dir):
    """Run exactly one steady zero-D and one one-second RC transient HTTP job."""
    url = urlsplit(base_url)
    require(url.scheme == "http" and url.hostname == "127.0.0.1" and url.port is not None and
            url.username is None and url.password is None and url.path in ("", "/") and not url.query and not url.fragment,
            "standalone smoke requires a loopback HTTP base URL")
    output = Path(output_dir)
    output.mkdir(exist_ok=False)
    (output / "zero-d").mkdir()
    (output / "transient").mkdir()
    exchanges = []

    def request(path, name, payload=None):
        raw_input = None if payload is None else encode(payload)
        input_name = name.split("/")[0] + "/input.json" if payload is not None else None
        if input_name:
            (output / input_name).write_bytes(raw_input)
        connection = HTTPConnection(url.hostname, url.port, timeout=100)
        try:
            method = "GET" if payload is None else "POST"
            connection.request(method, path, raw_input, {"Content-Type": "application/json"})
            response = connection.getresponse()
            raw = response.read(LIMIT + 1)
            require(len(raw) <= LIMIT, "standalone HTTP response exceeds byte budget")
            (output / name).write_bytes(raw)
            kind = response.getheader("Content-Type", "")
            exchanges.append({"method": method, "path": path, "status": response.status,
                              "content_type": kind, "input": input_name, "response": name})
            require(response.status == 200, "standalone HTTP request failed: " + path + " status=" + str(response.status))
            require(kind.split(";", 1)[0] == ("text/csv" if name.endswith(".csv") else "application/json"),
                    "standalone HTTP content type differs")
            return raw
        finally:
            connection.close()

    request("/api/examples", "zero-d/capability.json")
    zero = parse(request("/api/run", "zero-d/response.json", zero_d_input()))
    request(result_path(zero.get("csv"), ".csv"), "zero-d/waveform.csv")
    request("/api/transient", "transient/capability.json")
    transient = parse(request("/api/transient/run", "transient/response.json", transient_input()))
    request(result_path(transient.get("csv"), "-waveform.csv"), "transient/waveform.csv")
    request(result_path(transient.get("event_csv"), "-events.csv"), "transient/events.csv")
    metrics = analyze(output)
    capture = {"schema": "eon-standalone-http-capture.v1", "metrics": metrics, "http": exchanges,
               "files": {name: identity(output / name) for name in sorted(RAW_FILES)},
               "scope": "two short native HTTP cases; raw HTTP and CSV bytes; not original CLI stdout/stderr or full model acceptance",
               "exit_semantics": "Process exit is not exposed by HTTP. The server accepts zero-D exits 0/2 only with matching converged true/false; transient success accepts exit 0 only.",
               "verification_tool": identity(__file__)}
    (output / "capture.json").write_bytes(encode(capture))
    verify_capture(output)
    return metrics


def verify_capture(directory, bound=False):
    directory = Path(directory)
    extra = {"candidate.json", "binding.json"} if bound else set()
    paths = list(directory.rglob("*"))
    require(all(not path.is_symlink() and (path.is_file() or path.is_dir()) for path in paths) and
            {path.relative_to(directory).as_posix() for path in paths if path.is_file()} == RAW_FILES | {"capture.json"} | extra and
            {path.relative_to(directory).as_posix() for path in paths if path.is_dir()} == {"zero-d", "transient"},
            "unexpected standalone evidence members")
    capture = parse(read(directory / "capture.json"))
    require(capture.get("schema") == "eon-standalone-http-capture.v1" and set(capture.get("files", {})) == RAW_FILES,
            "invalid standalone capture")
    for name, item in capture["files"].items():
        file_identity(item)
        require(identity(directory / name) == item, "standalone raw evidence digest mismatch: " + name)
    metrics = analyze(directory)
    require(same_metrics(metrics, capture.get("metrics")), "standalone analytic replay mismatch")
    routes = [("GET", "/api/examples", None, "zero-d/capability.json"),
              ("POST", "/api/run", "zero-d/input.json", "zero-d/response.json"),
              ("GET", metrics["result_paths"]["zero_d"], None, "zero-d/waveform.csv"),
              ("GET", "/api/transient", None, "transient/capability.json"),
              ("POST", "/api/transient/run", "transient/input.json", "transient/response.json"),
              ("GET", metrics["result_paths"]["transient_waveform"], None, "transient/waveform.csv"),
              ("GET", metrics["result_paths"]["transient_events"], None, "transient/events.csv")]
    http = capture.get("http")
    require(isinstance(http, list) and len(http) == len(routes), "incomplete standalone HTTP transcript")
    for item, (method, path, input_name, response) in zip(http, routes):
        require(item.get("method") == method and item.get("path") == path and item.get("input") == input_name and
                item.get("response") == response and item.get("status") == 200 and
                item.get("content_type", "").split(";", 1)[0] == ("text/csv" if response.endswith(".csv") else "application/json"),
                "standalone HTTP identity or status mismatch")
    return capture


def candidate_binding(inventory, package):
    require(isinstance(package, dict), "missing standalone package identity")
    package = file_identity({key: package.get(key) for key in ("sha256", "bytes")})
    platform, pins = inventory.get("platform"), inventory.get("source_revisions")
    require(platform in PLATFORMS and isinstance(pins, dict) and set(pins) == PINS and all(
        isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value) for value in pins.values()),
        "standalone candidate requires full source revisions")
    windows = platform == "windows-x64"
    members = {"zero_d": "eon-cardio0d.exe" if windows else "bin/eon-cardio0d",
               "transient": "eon-transient.exe" if windows else "bin/eon-transient",
               "server": "gui/server.py", "transient_bridge": "gui/transient_bridge.py",
               "supervisor": "gui/native_process.py"}
    files = inventory.get("files", {})
    identities = {name: file_identity(files.get(member)) for name, member in members.items()}
    return {"schema": "eon-standalone-candidate.v1", "platform": platform, "package": package,
            "source_revisions": pins, "runtime_members": members, "runtime_files": identities,
            "binding_scope": "private candidate snapshot launched by the parent smoke; HTTP does not expose per-process executable identities"}


def bind_candidate(capture_dir, candidate_inventory, package):
    """Bind an already checked HTTP capture to the parent's verified candidate."""
    directory = Path(capture_dir)
    capture = verify_capture(directory)
    candidate = candidate_binding(candidate_inventory, package)
    (directory / "candidate.json").write_bytes(encode(candidate))
    binding = {"schema": "eon-standalone-evidence.v1", "package": candidate["package"],
               "source_revisions": candidate["source_revisions"], "platform": candidate["platform"],
               "capture": identity(directory / "capture.json"), "candidate": identity(directory / "candidate.json"),
               "metrics": capture["metrics"], "release_qualified": False,
               "binary_redistribution": "not_reviewed_no_binary_retained"}
    with (directory / "binding.json").open("xb") as output:
        output.write(encode(binding))
    verify(directory)
    return {"directory": directory.name, "binding": identity(directory / "binding.json"),
            "capture": identity(directory / "capture.json")}


def retain(destination, capture_dir, candidate_inventory, package):
    verify_capture(capture_dir)
    candidate_binding(candidate_inventory, package)
    destination = Path(destination)
    destination.mkdir(exist_ok=False)
    for subdirectory in ("zero-d", "transient"):
        (destination / subdirectory).mkdir()
    for name in sorted(RAW_FILES | {"capture.json"}):
        with (destination / name).open("xb") as output:
            output.write(read(Path(capture_dir) / name))
    return bind_candidate(destination, candidate_inventory, package)


def verify(directory, smoke_receipt=None):
    directory = Path(directory)
    capture = verify_capture(directory, bound=True)
    binding, candidate = (parse(read(directory / name)) for name in ("binding.json", "candidate.json"))
    require(binding.get("schema") == "eon-standalone-evidence.v1" and binding.get("release_qualified") is False and
            binding.get("binary_redistribution") == "not_reviewed_no_binary_retained" and
            binding.get("capture") == identity(directory / "capture.json") and
            binding.get("candidate") == identity(directory / "candidate.json") and
            binding.get("metrics") == capture["metrics"], "standalone binding or capture identity mismatch")
    members, runtime = candidate.get("runtime_members", {}), candidate.get("runtime_files", {})
    inventory = {"platform": candidate.get("platform"), "source_revisions": candidate.get("source_revisions"),
                 "files": {path: runtime.get(key) for key, path in members.items()}}
    require(candidate == candidate_binding(inventory, candidate.get("package")) and
            all(binding.get(key) == candidate[key] for key in ("platform", "package", "source_revisions")),
            "standalone candidate/package/source mismatch")
    if smoke_receipt is not None:
        smoke = parse(read(smoke_receipt))
        package = {key: smoke.get("package", {}).get(key) for key in ("sha256", "bytes")}
        require(package == binding["package"] and smoke.get("source_revisions") == binding["source_revisions"] and
                smoke.get("standalone") == binding["metrics"] and smoke.get("standalone_evidence") == {
                    "directory": directory.name, "binding": identity(directory / "binding.json"),
                    "capture": identity(directory / "capture.json")}, "standalone smoke/evidence binding mismatch")
    return binding


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--smoke-receipt", type=Path)
    args = parser.parse_args()
    result = verify(args.directory, args.smoke_receipt)
    print(json.dumps({"schema": result["schema"], "metrics": result["metrics"], "release_qualified": False}))
