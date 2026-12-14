"""Retain and replay candidate smoke evidence without publishing native binaries."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
from native_download import (JSON_LIMIT, RAW_LIMIT, REPORT, parse, require,
                             verify_native_download, verify_offline_report)

ZIP_LIMIT = RAW_LIMIT + JSON_LIMIT + 65536
PLATFORMS = {"linux-x86_64-ubuntu-24.04", "windows-x64"}
PINS = {"gui_cardio0d", "coupling", "coupled_cardio0d", "coupled_cardio1d"}
BASE_FILES = {"native-evidence.zip", "native-report.json", "graph.json", "manifest.json",
              "complete.json", "source-lock-receipt.json", "candidate-files.json"}
OPTIONAL_FILES = {"candidate-manifest.json", "candidate-notice.txt", "browser-report.json",
                  "offline-report.json"}


def identity(path):
    h, size = hashlib.sha256(), 0
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return {"sha256": h.hexdigest(), "bytes": size}


def read(path, limit=JSON_LIMIT):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "nonregular evidence file: " + str(path))
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "evidence file exceeds byte budget: " + path.name)
    return raw


def check_identity(value):
    require(isinstance(value, dict) and set(value) == {"sha256", "bytes"} and
            isinstance(value["sha256"], str) and re.fullmatch("[0-9a-f]{64}", value["sha256"]) and
            type(value["bytes"]) is int and value["bytes"] > 0, "invalid file identity")


def package_identity(value):
    # The Windows private-snapshot receipt also records its extraction method.
    require(isinstance(value, dict), "invalid package identity")
    result = {k: value.get(k) for k in ("sha256", "bytes")}
    check_identity(result)
    return result


def source_pins(raw):
    lock = parse(raw)
    require(isinstance(lock, dict) and type(lock.get("schema_version")) is int and lock["schema_version"] == 1 and
            lock.get("scope") == "native-candidate" and lock.get("release_qualified") is False,
            "full source-lock receipt required; release qualification must remain false")
    pins = lock.get("source_revisions")
    require(isinstance(pins, dict) and set(pins) == PINS and all(
        isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value) for value in pins.values()),
        "source-lock receipt requires four full source revisions")
    return pins


def notice_pins(raw):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate native notice key")
        return result
    def invalid(value):
        raise ValueError("nonfinite native notice value: " + value)
    notice, _ = json.JSONDecoder(object_pairs_hook=unique, parse_constant=invalid).raw_decode(raw.decode("utf-8"))
    return notice.get("source_revisions")


def candidate_snapshot(root, source_lock, platform, host_python=None):
    """Capture metadata from the exact private snapshot before launching it.

    Callers obtain the package identity from their existing private ZIP snapshot
    verifier. No binary is copied into the retained evidence directory.
    """
    require(platform in PLATFORMS, "unsupported candidate platform")
    root = Path(root)
    lock_raw = read(source_lock)
    pins = source_pins(lock_raw)
    files, total = {}, 0
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink(), "nonregular candidate entry")
        if path.is_dir():
            continue
        require(stat.S_ISREG(path.stat().st_mode), "nonregular candidate entry")
        item = identity(path)
        total += item["bytes"]
        files[path.relative_to(root).as_posix()] = item
        require(len(files) <= 20000 and total <= 1024 * 1024 * 1024, "candidate inventory budget exceeded")
    windows = platform == "windows-x64"
    source_name = "candidate-notice.txt" if windows else "candidate-manifest.json"
    source_member = "multiscale/NOTICE.txt" if windows else source_name
    source_raw = read(root / source_member)
    runtime_members = {"compiler_sha256": "multiscale/multiscale_graph.py",
                       "runner_sha256": "multiscale/eon-multiscale" + (".exe" if windows else ""),
                       "python_sha256": "runtime/python.exe" if windows else None}
    runtime = {}
    for key, member in runtime_members.items():
        if member is None:
            require(host_python is not None, "host Python identity required")
            runtime[key] = identity(host_python)
        else:
            require(member in files, "candidate runtime member missing: " + member)
            runtime[key] = files[member]
    inventory = {"schema": "eon-candidate-file-inventory.v1", "platform": platform,
                 "source_revisions": pins, "files": files, "runtime_members": runtime_members,
                 "runtime": runtime}
    check_candidate(inventory, lock_raw, source_raw)
    return {"inventory": inventory, "source_lock": lock_raw, "source_name": source_name,
            "source_metadata": source_raw}


def check_candidate(inventory, lock_raw, source_raw):
    require(isinstance(inventory, dict) and inventory.get("schema") == "eon-candidate-file-inventory.v1"
            and inventory.get("platform") in PLATFORMS, "invalid candidate inventory")
    pins = source_pins(lock_raw)
    require(inventory.get("source_revisions") == pins, "candidate/source-lock revision mismatch")
    files = inventory.get("files")
    require(isinstance(files, dict) and 0 < len(files) <= 20000, "invalid candidate files")
    for name, item in files.items():
        require(isinstance(name, str) and "\\" not in name and not name.startswith("/") and
                all(part not in ("", ".", "..") for part in name.split("/")), "invalid candidate file name")
        # Empty package files may be legitimate; runtime files must be nonempty.
        require(isinstance(item, dict) and set(item) == {"sha256", "bytes"} and
                type(item["bytes"]) is int and item["bytes"] >= 0 and
                isinstance(item["sha256"], str) and re.fullmatch("[0-9a-f]{64}", item["sha256"]),
                "invalid candidate file identity")
    require(sum(item["bytes"] for item in files.values()) <= 1024 * 1024 * 1024, "candidate inventory budget exceeded")
    windows = inventory["platform"] == "windows-x64"
    member = "multiscale/NOTICE.txt" if windows else "candidate-manifest.json"
    require(files.get(member) == {"bytes": len(source_raw), "sha256": hashlib.sha256(source_raw).hexdigest()},
            "candidate source metadata digest mismatch")
    if windows:
        require(notice_pins(source_raw) == {"EONCardioCoupling": pins["coupling"],
                    "EONCardio0D": pins["coupled_cardio0d"], "EONCardio1D": pins["coupled_cardio1d"]},
                "Windows native source pins mismatch")
    else:
        manifest = parse(source_raw)
        require(manifest.get("schema") == "eon-linux-candidate.v1" and
                manifest.get("platform") == inventory["platform"] and manifest.get("source_revisions") == pins and
                manifest.get("redistribution") == "not_reviewed_no_binary_publication" and
                manifest.get("files") == {name: item for name, item in files.items() if name != member},
                "Linux candidate manifest mismatch")
    expected = {"compiler_sha256": "multiscale/multiscale_graph.py",
                "runner_sha256": "multiscale/eon-multiscale" + (".exe" if windows else ""),
                "python_sha256": "runtime/python.exe" if windows else None}
    require(inventory.get("runtime_members") == expected and
            isinstance(inventory.get("runtime"), dict) and set(inventory["runtime"]) == set(expected),
            "invalid candidate runtime bindings")
    for key, member in expected.items():
        check_identity(inventory["runtime"][key])
        require(member is None or files.get(member) == inventory["runtime"][key], "candidate runtime identity mismatch")
    return pins


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def retain(destination, native_zip, candidate, package, browser_report=None, offline_report=None):
    """Publish a new directory only after every native/source/runtime check passes."""
    destination = Path(destination)
    require(not destination.exists() and not destination.is_symlink(), "evidence destination already exists")
    package = package_identity(package)
    require((browser_report is None) == (offline_report is None), "both original browser reports are required")
    require(candidate.get("source_name") in {"candidate-manifest.json", "candidate-notice.txt"},
            "invalid candidate source metadata name")
    if browser_report is not None:
        require(isinstance(browser_report, bytes) and isinstance(offline_report, bytes) and
                len(browser_report) <= JSON_LIMIT and len(offline_report) <= JSON_LIMIT,
                "browser report exceeds byte budget")
    with tempfile.TemporaryDirectory(prefix=".native-evidence-", dir=destination.parent) as temp:
        output = Path(temp) / "evidence"
        output.mkdir()
        # Fixed whitelist: never copy the candidate executable ZIP or arbitrary attachments.
        with Path(native_zip).open("rb") as src, (output / "native-evidence.zip").open("xb") as dst:
            size = 0
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                size += len(chunk)
                require(size <= ZIP_LIMIT, "native ZIP exceeds byte budget")
                dst.write(chunk)
        with zipfile.ZipFile(output / "native-evidence.zip") as z:
            # Bound metadata reads before any decompression or allocation.
            for name in (REPORT, "graph.json", "manifest.json", "complete.json"):
                require(z.getinfo(name).file_size <= JSON_LIMIT, "native JSON exceeds byte budget")
            native_raw = z.read(REPORT)
            report = parse(native_raw)
            verify_native_download(output / "native-evidence.zip", report)
            for name in ("graph.json", "manifest.json", "complete.json"):
                (output / name).write_bytes(z.read(name))
        (output / "native-report.json").write_bytes(native_raw)
        (output / "source-lock-receipt.json").write_bytes(candidate["source_lock"])
        (output / candidate["source_name"]).write_bytes(candidate["source_metadata"])
        inventory = dict(candidate["inventory"], package=package)
        (output / "candidate-files.json").write_bytes(encode(inventory))
        if browser_report is not None:
            (output / "browser-report.json").write_bytes(browser_report)
            (output / "offline-report.json").write_bytes(offline_report)
        binding = {"schema": "eon-candidate-native-evidence.v1", "platform": inventory["platform"],
                   "package": package, "source_revisions": inventory["source_revisions"],
                   "job_id": report["job_id"], "provenance": report["provenance"],
                   "native_file_inventory": report["native_file_inventory"],
                   "browser_offline_reopen": browser_report is not None,
                   "release_qualified": False, "binary_redistribution": "not_reviewed_no_binary_retained",
                   "files": {p.name: identity(p) for p in sorted(output.iterdir())},
                   "verification_tools": {"tools/release/native_evidence.py": identity(__file__),
                       "tools/linux/native_download.py": identity(Path(__file__).resolve().parents[1] / "linux/native_download.py")}}
        (output / "binding.json").write_bytes(encode(binding))
        verify(output)
        # Reserve a new directory atomically; an existing empty directory must
        # not be replaced either. Publish the completion binding last.
        destination.mkdir()
        for path in sorted(output.iterdir(), key=lambda p: (p.name == "binding.json", p.name)):
            os.link(path, destination / path.name)
    return {"directory": destination.name, "binding": identity(destination / "binding.json"),
            "native_archive": identity(destination / "native-evidence.zip")}


def verify(directory, smoke_receipt=None):
    """Read-only replay of retained bytes; never import or dispatch native solvers."""
    directory = Path(directory)
    binding = parse(read(directory / "binding.json"))
    require(binding.get("schema") == "eon-candidate-native-evidence.v1" and
            binding.get("release_qualified") is False and
            binding.get("binary_redistribution") == "not_reviewed_no_binary_retained", "invalid evidence binding")
    listed = binding.get("files")
    require(isinstance(listed, dict) and BASE_FILES <= set(listed) <= BASE_FILES | OPTIONAL_FILES and
            {p.name for p in directory.iterdir()} == set(listed) | {"binding.json"}, "unexpected retained evidence file set")
    for name, item in listed.items():
        check_identity(item)
        require(item["bytes"] <= (ZIP_LIMIT if name == "native-evidence.zip" else JSON_LIMIT), "retained evidence byte budget exceeded")
        path = directory / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == item["bytes"] and
                identity(path) == item, "retained evidence digest mismatch: " + name)
    inventory = parse(read(directory / "candidate-files.json"))
    windows = inventory.get("platform") == "windows-x64"
    source_name = "candidate-notice.txt" if windows else "candidate-manifest.json"
    require(set(listed) & {"candidate-manifest.json", "candidate-notice.txt"} == {source_name}, "wrong candidate source metadata")
    pins = check_candidate(inventory, read(directory / "source-lock-receipt.json"), read(directory / source_name))
    package = package_identity(binding.get("package"))
    require(inventory.get("package") == package and binding.get("source_revisions") == pins and
            binding.get("platform") == inventory["platform"], "candidate/package/source binding mismatch")
    report = parse(read(directory / "native-report.json"))
    verify_native_download(directory / "native-evidence.zip", report)
    with zipfile.ZipFile(directory / "native-evidence.zip") as z:
        require(z.read(REPORT) == read(directory / "native-report.json"), "native report bytes differ")
        for name in ("graph.json", "manifest.json", "complete.json"):
            require(z.read(name) == read(directory / name), "original native metadata bytes differ: " + name)
    require(binding.get("job_id") == report["job_id"] and binding.get("provenance") == report["provenance"] and
            binding.get("native_file_inventory") == report["native_file_inventory"], "native job binding mismatch")
    require(report["provenance"].get("runtime") == {key: item["sha256"] for key, item in inventory["runtime"].items()},
            "native runtime differs from tested candidate")
    browser_files = set(listed) & {"browser-report.json", "offline-report.json"}
    require(type(binding.get("browser_offline_reopen")) is bool and
            browser_files == ({"browser-report.json", "offline-report.json"} if binding["browser_offline_reopen"] else set()),
            "incomplete browser evidence pair")
    if browser_files:
        browser, offline = (parse(read(directory / name)) for name in ("browser-report.json", "offline-report.json"))
        verify_native_download(directory / "native-evidence.zip", browser)
        verify_offline_report(browser, offline)
    if smoke_receipt is not None:
        smoke = parse(read(smoke_receipt))
        native = smoke.get("native", smoke)
        require(package_identity(smoke.get("package")) == package and smoke.get("source_revisions") == pins and
                native.get("job_id") == report["job_id"] and native.get("provenance") == report["provenance"] and
                native.get("accepted_steps") == report["native_completion"]["accepted_steps"], "smoke/evidence binding mismatch")
        require(smoke.get("native_evidence") == {"directory": directory.name, "binding": identity(directory / "binding.json"),
                "native_archive": listed["native-evidence.zip"]}, "smoke evidence digest mismatch")
    return binding


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--smoke-receipt", type=Path)
    args = parser.parse_args()
    result = verify(args.directory, args.smoke_receipt)
    print(json.dumps({"schema": result["schema"], "job_id": result["job_id"],
                      "package": result["package"], "release_qualified": False}))
