"""Read-only verification of one transient smoke's raw evidence ZIP."""
import hashlib
import json
import math
from pathlib import Path
import re
import zipfile

RAW_LIMIT = 64 * 1024 * 1024
JSON_LIMIT = 16 * 1024 * 1024
REPORT = "native-computation-report.json"
FILES = {"graph.json", "manifest.json", "complete.json", "interfaces.csv",
         "fields.csv", "lumped.csv", "ledger.csv", "exchanges.csv"}
IDENTITY = ("format", "schema_version", "job_id", "mode", "converged", "provenance",
            "manifest", "native_completion", "periodic_metadata", "retained_native_files", "native_file_inventory")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(raw):
    def unique(pairs):
        out = dict(pairs)
        require(len(out) == len(pairs), "duplicate JSON key")
        return out
    def invalid(value):
        raise ValueError("nonfinite JSON value: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def check_report(report):
    require(isinstance(report, dict) and report.get("format") == "eon-native-computation-report" and
            report.get("schema_version") == 1 and report.get("mode") == "transient" and
            report.get("converged") is None and report.get("periodic_metadata") is None and
            isinstance(report.get("job_id"), str) and re.fullmatch("[0-9a-f]{32}", report["job_id"]),
            "not a completed transient evidence report")
    require(set(report["retained_native_files"]) == FILES and len(report["retained_native_files"]) == len(FILES),
            "incorrect retained native files")
    inv = report["native_file_inventory"]
    require(isinstance(inv, dict) and set(inv) == FILES, "incorrect native inventory")
    for item in inv.values():
        require(isinstance(item, dict) and set(item) == {"bytes", "sha256"} and
                type(item["bytes"]) is int and 0 <= item["bytes"] <= RAW_LIMIT and
                isinstance(item["sha256"], str) and re.fullmatch("[0-9a-f]{64}", item["sha256"]),
                "invalid native inventory entry")
    require(sum(item["bytes"] for item in inv.values()) <= RAW_LIMIT, "native evidence budget exceeded")
    for name, key in (("graph.json", "source_graph_sha256"), ("manifest.json", "manifest_sha256"),
                      ("complete.json", "completion_sha256")):
        require(report["provenance"].get(key) == inv[name]["sha256"], "native provenance mismatch")
    complete = report["native_completion"]
    require(complete.get("status") == "completed" and complete.get("mode") != "periodic" and
            type(complete.get("accepted_steps")) is int and complete["accepted_steps"] > 0,
            "native completion receipt missing")
    return inv


def verify_native_download(path, report):
    """Check raw byte hashes and the identity common to GUI and minimal ZIP reports."""
    inv = check_report(report)
    require(Path(path).stat().st_size <= RAW_LIMIT + JSON_LIMIT + 65536, "native ZIP too large")
    with zipfile.ZipFile(path) as z:
        members = z.infolist()
        require(len(members) == len(FILES) + 1 and {m.filename for m in members} == FILES | {REPORT},
                "native ZIP member set or multiplicity mismatch")
        for m in members:
            require(m.orig_filename == m.filename and not m.is_dir() and not m.flag_bits & 1 and
                    m.compress_type == zipfile.ZIP_STORED and m.compress_size == m.file_size,
                    "unexpected native ZIP member encoding")
            require(m.file_size <= JSON_LIMIT if m.filename == REPORT else m.file_size == inv[m.filename]["bytes"],
                    "native ZIP declared size mismatch")
        embedded = parse(z.read(REPORT))
        check_report(embedded)
        require(all(embedded.get(key) == report.get(key) for key in IDENTITY), "embedded and GUI report identity mismatch")
        for name, item in inv.items():
            raw = z.read(name)
            require(len(raw) == item["bytes"] and hashlib.sha256(raw).hexdigest() == item["sha256"],
                    "original native file digest mismatch: " + name)
            if name == "graph.json":
                require(parse(raw).get("version") == 2, "original graph version mismatch")
            elif name == "manifest.json":
                require(parse(raw) == report["manifest"], "raw manifest differs from report")
            elif name == "complete.json":
                require(parse(raw) == report["native_completion"], "raw completion differs from report")
    return embedded


def verify_offline_report(online, offline):
    """No solver invocation: verify browser reopening preserves the original identity."""
    check_report(online)
    check_report(offline)
    require(offline.get("result_source") == "offline_verified_native_evidence" and
            all(offline.get(key) == online.get(key) for key in IDENTITY), "offline report identity mismatch")
    a, b = online.get("independent_transient_audit"), offline.get("independent_transient_audit")
    require(isinstance(a, dict) and isinstance(b, dict) and a == b, "offline independent audit mismatch")
    residual = max(j["max_abs_residual"] for j in b["junctions"])
    require(math.isfinite(residual) and residual < 1e-11, "offline residual exceeds smoke gate")
