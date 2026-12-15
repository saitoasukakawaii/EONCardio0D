"""Run the exact Linux candidate in a runtime-only Ubuntu 24.04 container.

This is an installation/loader and short native HTTP check. The separate
browser smoke covers the GUI. Neither check qualifies arbitrary models or
public redistribution. The runtime container never receives a source tree.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import queue
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from candidate import ROOT, EXECUTABLES, identity, reopen, require
from native_download import JSON_LIMIT, RAW_LIMIT, REPORT, parse, verify_native_download
from runtime_evidence import audit_native_zip

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from standalone_smoke import run_http_smoke, bind_candidate


DEVELOPMENT_TOOLS = ("gcc", "g++", "gfortran", "cc", "c++", "cmake", "ninja", "git")


def runtime_inventory():
    release = platform.freedesktop_os_release()
    require(release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04" and
            platform.machine() == "x86_64", "expected Ubuntu 24.04 x86_64 runtime")
    require(os.geteuid() != 0, "runtime smoke must run without root privileges")
    require(os.environ.get("PATH") == "/usr/bin:/bin", "unexpected runtime PATH")
    require(not any(shutil.which(tool) for tool in DEVELOPMENT_TOOLS),
            "a development tool is present in the clean runtime")
    require(not any(key.startswith(("EON_", "PYTHON")) or key in ("LD_LIBRARY_PATH", "LD_PRELOAD")
                    for key in os.environ), "inherited development environment")
    import yaml
    packages = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\n"], text=True, timeout=20)
    return {"os_release": release, "machine": platform.machine(), "uid": os.geteuid(),
            "python": platform.python_version(), "pyyaml": yaml.__version__,
            "packages": packages.splitlines(), "development_tools_present": []}


def stop(process, reader=None):
    # The smoke launches this server as a new session, so this group contains
    # only its own service/native children. A child can hold stdout open after
    # the service exits; reaping only the direct process would leave the reader
    # blocked and make buffered stdout.close() wait indefinitely.
    def group_signal(value):
        try:
            os.killpg(process.pid, value)
        except ProcessLookupError:
            pass
    group_signal(signal.SIGTERM)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    finally:
        group_signal(signal.SIGKILL)
    process.wait(timeout=10)
    if reader is not None:
        reader.join(timeout=5)
        # Do not acquire a BufferedReader lock held by a surviving reader.
        require(not reader.is_alive(), "startup reader did not close after process-group cleanup")
    process.stdout.close()


def smoke(archive, output):
    inventory = runtime_inventory()
    output = Path(output)
    output.mkdir(exist_ok=False)
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "TMPDIR": "/tmp"}
    with tempfile.TemporaryDirectory(prefix="EON clean runtime ") as tmp:
        work = Path(tmp)
        checked, package, manifest_id, manifest = reopen(archive, work / "private candidate")
        # Validate the private snapshot before passing it to the user's normal
        # installer. Run only the ordinary unzip result, without chmod repair.
        installation = work / "ordinary installation"
        subprocess.run(["/usr/bin/unzip", "-q", str(checked.parent / "candidate.zip"),
                        "-d", str(installation)], env=env, check=True, timeout=30,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        root = installation / ROOT
        expected = {**manifest["files"], "candidate-manifest.json": manifest_id}
        require({path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
                == set(expected), "ordinary installation inventory differs from candidate")
        for relative, file_identity in expected.items():
            path = root / relative
            mode = 0o755 if relative in EXECUTABLES else 0o644
            require(not path.is_symlink() and identity(path) == file_identity and
                    stat.S_IMODE(path.stat().st_mode) == mode and
                    os.access(path, os.X_OK) == (relative in EXECUTABLES),
                    "ordinary installation bytes or permissions differ: " + relative)
        loaders = {}
        for relative in ("bin/eon-plot","bin/eon-cardio0d", "bin/eon-transient", "multiscale/eon-multiscale"):
            check = subprocess.run(["ldd", str(root / relative)], env=env, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
            require(check.returncode == 0 and "not found" not in check.stdout,
                    "candidate shared libraries unavailable: " + relative + "\n" + check.stdout)
            loaders[relative] = check.stdout
        with (output / "server-stderr.log").open("xb") as log:
            process = subprocess.Popen([str(root / "START.sh"), "--no-browser", "--port", "0"],
                                       cwd=work, env=env, stdout=subprocess.PIPE, stderr=log,
                                       start_new_session=True)
            reader = None
            try:
                lines = queue.Queue()
                reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
                reader.start()
                first = lines.get(timeout=30).decode("utf-8")
                match = re.search(r"http://127\.0\.0\.1:[0-9]+/", first)
                require(match is not None, "candidate did not start its loopback service")
                base = match.group()
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

                # Exercise both other shipped executables on this exact
                # installation, then reuse the service slot for the mixed job.
                standalone_dir = output / "standalone"
                standalone = run_http_smoke(base, standalone_dir)
                standalone_binding = bind_candidate(standalone_dir, manifest, package)

                def request(route, payload=None, limit=JSON_LIMIT):
                    require(isinstance(route, str) and not route.startswith("//") and
                            ":" not in route and ".." not in route.split("/"), "nonlocal smoke route")
                    data = None if payload is None else json.dumps(payload, allow_nan=False).encode("utf-8")
                    req = urllib.request.Request(base + route.lstrip("/"), data,
                                                 {"Content-Type": "application/json"})
                    with opener.open(req, timeout=30) as response:
                        require(response.geturl().startswith(base), "smoke request left loopback service")
                        raw = response.read(limit + 1)
                    require(len(raw) <= limit, "oversized smoke response")
                    return raw

                figure = parse(request("api/plot", {"limits": [0, 2, -1, 1], "series": [[[0, -1], [1, 0], [2, 1]]]}))
                require(figure == {"engine": "Matplot++", "paths": [[[0, 400], [400, 200], [800, 0]]]},
                        "packaged Matplot++ projection failed")
                api = parse(request("api/multiscale"))
                require(api["available"] and api["compiler_available"], "packaged mixed runtime unavailable")
                graph = parse(request("multiscale-example.json"))
                compiled = parse(request("api/multiscale/compile", {"graph": graph}))["manifest"]
                require(compiled["junctions"], "candidate example has no native interface")
                one_d = [domain for domain in compiled["domains"] if domain["dimension"] == "1d"]
                require(one_d and all(domain["config"]["solver"].get("couplingConservativeJunctions") is True
                                      for domain in one_d), "candidate did not select conservative 1D junctions")
                job = parse(request("api/multiscale/jobs", {"graph": graph}))
                job_id = job["id"]
                require(re.fullmatch("[0-9a-f]{32}", job_id), "invalid native job identity")
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    job = parse(request("api/multiscale/jobs/" + job_id))
                    if job["status"] in ("completed", "failed", "cancelled"):
                        break
                    time.sleep(0.15)
                require(job["status"] == "completed", "clean runtime native job did not complete: " + str(job))
                raw = request("api/multiscale/jobs/" + job_id + "/evidence.zip",
                              limit=RAW_LIMIT + JSON_LIMIT + 65536)
                native_path = output / "native-evidence.zip"
                native_path.write_bytes(raw)
                with zipfile.ZipFile(native_path) as zipped:
                    entry = zipped.getinfo(REPORT)
                    require(entry.file_size <= JSON_LIMIT, "oversized embedded native report")
                    report = parse(zipped.read(entry))
                verify_native_download(native_path, report)
                require(report["job_id"] == job_id and report["manifest"] == compiled,
                        "completed candidate manifest or job identity differs")
                require(report["provenance"] == job["summary"]["provenance"] and
                        report["native_file_inventory"] == job["summary"]["native_file_inventory"],
                        "native ZIP differs from live completion identity")
                expected_runtime = {
                    "compiler_sha256": manifest["files"]["multiscale/multiscale_graph.py"]["sha256"],
                    "runner_sha256": manifest["files"]["multiscale/eon-multiscale"]["sha256"],
                    "python_sha256": identity(Path("/usr/bin/python3"))["sha256"],
                }
                require(report["provenance"]["runtime"] == expected_runtime,
                        "completed native runtime differs from the candidate and container Python")
                native_audit = audit_native_zip(native_path, report)
                result = {"format": "eon-linux-clean-runtime-smoke", "schema_version": 1,
                          "package": package, "candidate_manifest": manifest_id,
                          "source_revisions": manifest["source_revisions"],
                          "installation": {"method": "Info-ZIP unzip", "permissions_repaired": False,
                                           "checked_files": len(expected),
                                           "executable_members": sorted(EXECUTABLES)},
                          "runtime": inventory, "loader_inventory": loaders,
                          "standalone": standalone,
                          "standalone_evidence": standalone_binding,
                          "verifiers": {name: identity(Path(__file__).parent / name) for name in
                                        ("smoke_clean_runtime.py", "candidate.py", "native_download.py", "runtime_evidence.py")},
                          "native_zip": identity(native_path),
                          "native": {"job_id": job_id, "accepted_steps": report["native_completion"]["accepted_steps"],
                                     "field_rows": native_audit["field_rows"],
                                     "max_interface_residual_m3": native_audit["max_interface_residual_m3"],
                                     "raw_audit": native_audit,
                                     "provenance": report["provenance"],
                                     "native_file_inventory": report["native_file_inventory"]},
                          "scope": "runtime-only Ubuntu 24.04 container; local HTTP and short native calculation, no browser or desktop installer claim",
                          "redistribution": "not_reviewed_no_binary_publication"}
                (output / "candidate-manifest.json").write_bytes((root / "candidate-manifest.json").read_bytes())
                (output / "native-computation-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            finally:
                stop(process, reader)
    with (output / "clean-runtime-smoke.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    smoke(args.archive, args.output)
