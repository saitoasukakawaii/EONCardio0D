"""Opt-in qualification of a relocated, real Windows mixed-solver bundle."""
import argparse
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from package_identity import run_bound_smoke

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from native_evidence import (JSON_LIMIT, ZIP_LIMIT, REPORT, candidate_snapshot, parse,
                             retain, verify_native_download)
import standalone_smoke


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def smoke(bundle, evidence_path=None, *, capture=None, source_lock_receipt=None):
    check(os.name == "nt", "Run the portable mixed qualification on Windows")
    with tempfile.TemporaryDirectory(prefix="eon-mixed-") as tmp:
        work = Path(tmp)
        app = work / "便携版 混合计算"
        shutil.copytree(bundle, app)
        if capture is not None:
            capture["candidate"] = candidate_snapshot(app, source_lock_receipt, "windows-x64")
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("PYTHON", "EON_MULTISCALE_", "EON_OPT_"))}
        env.update(PATH=os.path.join(os.environ["SystemRoot"], "System32"),
                   TEMP=str(work), TMP=str(work))
        proc = subprocess.Popen([str(app/"EONCardio0D-GUI.exe"), "--no-browser", "--port", "0"],
                                cwd=work, env=env, stdout=subprocess.PIPE)
        try:
            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
            first = lines.get(timeout=30).decode("utf-8")
            match = re.search(r"http://127\.0\.0\.1:[0-9]+/", first)
            check(match, "GUI did not print its local URL: " + first)
            standalone_capture = (capture["directory"] if capture is not None else work) / "standalone-http"
            standalone = standalone_smoke.run_http_smoke(match.group(), standalone_capture)
            if capture is not None:
                capture["standalone_dir"] = standalone_capture
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def request(path, payload=None, limit=JSON_LIMIT):
                data = json.dumps(payload).encode() if payload is not None else None
                req = urllib.request.Request(match.group() + path.lstrip("/"), data,
                                             {"Content-Type": "application/json"})
                with opener.open(req, timeout=20) as res:
                    raw = res.read(limit + 1)
                    check(len(raw) <= limit, "HTTP response exceeds smoke byte budget")
                    return raw

            figure = json.loads(request("api/plot", {"limits": [0, 2, -1, 1], "series": [[[0, -1], [1, 0], [2, 1]]]}))
            check(figure == {"engine": "Matplot++", "paths": [[[0, 400], [400, 200], [800, 0]]]},
                    "packaged Matplot++ projection failed")
            api = json.loads(request("api/multiscale"))
            check(api["available"] and api["compiler_available"], "Packaged mixed runtime was not discovered")
            graph = json.loads(request("multiscale-example.json"))
            compiled = json.loads(request("api/multiscale/compile", {"graph": graph}))
            check(compiled["manifest"]["junctions"], "No compiled native interface")
            job = json.loads(request("api/multiscale/jobs", {"graph": graph}))
            ident = job["id"]
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                job = json.loads(request("api/multiscale/jobs/" + ident))
                if job["status"] in ("completed", "failed", "cancelled"):
                    break
                time.sleep(.15)
            check(job["status"] == "completed", "Native mixed job failed: " + json.dumps(job))
            files = job["files"]
            receipt = json.loads(request(files["complete.json"]))
            manifest = json.loads(request(files["manifest.json"]))
            check(receipt["status"] == "completed" and receipt["accepted_steps"] > 0, "Missing native completion")
            check(manifest == compiled["manifest"], "Compiled and completed manifests differ")
            rows = list(csv.DictReader(io.StringIO(request(files["interfaces.csv"]).decode("utf-8"))))
            check(rows and all(math.isfinite(float(r["residual_m3"])) and abs(float(r["residual_m3"])) < 1e-11 for r in rows),
                  "Native interface volume audit failed")
            fields = list(csv.DictReader(io.StringIO(request(files["fields.csv"]).decode("utf-8"))))
            check(fields and all(math.isfinite(float(r["area_m2"])) and float(r["area_m2"]) > 0 for r in fields),
                  "Invalid committed native area")
            inventory=job["summary"]["native_file_inventory"]
            check(set(inventory)==set(files),"Native evidence inventory incomplete")
            for name,entry in inventory.items():
                raw=request(files[name])
                check(len(raw)==entry["bytes"] and hashlib.sha256(raw).hexdigest()==entry["sha256"],
                      "Native evidence digest mismatch: "+name)
            if capture is not None:
                native_path = capture["directory"] / "native-evidence.zip"
                with native_path.open("xb") as output:
                    output.write(request("api/multiscale/jobs/" + ident + "/evidence.zip", limit=ZIP_LIMIT))
                with zipfile.ZipFile(native_path) as z:
                    check(z.getinfo(REPORT).file_size <= JSON_LIMIT, "Native report exceeds byte budget")
                    report = parse(z.read(REPORT))
                check(report["job_id"] == ident and report["manifest"] == manifest and
                      report["native_completion"] == receipt and report["native_file_inventory"] == inventory and
                      report["provenance"] == job["summary"]["provenance"],
                      "Downloaded native ZIP differs from the completed HTTP job")
                verify_native_download(native_path, report)
                capture["native_path"] = native_path
            result = {"format":"eon-windows-mixed-smoke-receipt",
                      "scope":"relocated Windows short native transient qualification, not a release or literature claim",
                      "job_id":ident,"accepted_steps":receipt["accepted_steps"],"raw_fields_rows":len(fields),
                      "max_interface_residual_m3":max(abs(float(r["residual_m3"])) for r in rows),
                      "native_file_inventory":inventory,"provenance":job["summary"]["provenance"],
                      "standalone":standalone}
            if evidence_path:
                evidence_path.write_text(json.dumps(result, indent=2),encoding="utf-8")
            print("Relocated Windows mixed bundle: compiler, solver, native receipt and interface audit OK", flush=True)
            return result
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            proc.stdout.close()


def run_package(package, receipt_path=None, evidence_dir=None, source_lock_receipt=None):
    check((evidence_dir is None) == (source_lock_receipt is None),
          "--evidence-dir and --source-lock-receipt must be supplied together")
    if evidence_dir is None:
        return run_bound_smoke(package, smoke, receipt_path)
    check(receipt_path is not None and not receipt_path.exists() and not receipt_path.is_symlink(),
          "A new --receipt is required when retaining native evidence")
    check(not evidence_dir.exists() and not evidence_dir.is_symlink(), "A new evidence directory is required")
    standalone_evidence_dir = evidence_dir.with_name(evidence_dir.name + "-standalone")
    check(not standalone_evidence_dir.exists() and not standalone_evidence_dir.is_symlink(),
          "A new standalone evidence directory is required")
    with tempfile.TemporaryDirectory(prefix="eon-native-evidence-") as temporary:
        capture = {"directory": Path(temporary)}
        bound = run_bound_smoke(package, lambda bundle: smoke(
            bundle, capture=capture, source_lock_receipt=source_lock_receipt))
        bound["source_revisions"] = capture["candidate"]["inventory"]["source_revisions"]
        bound["native_evidence"] = retain(evidence_dir, capture["native_path"], capture["candidate"], bound["package"])
        if "standalone" in bound:
            bound["standalone_evidence"] = standalone_smoke.retain(
                standalone_evidence_dir, capture["standalone_dir"], capture["candidate"]["inventory"], bound["package"])
        with receipt_path.open("x", encoding="utf-8") as output:
            json.dump(bound, output, indent=2, allow_nan=False)
            output.write("\n")
    return bound


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bundle", type=Path, help="Legacy directory smoke; no ZIP identity claim")
    source.add_argument("--package", type=Path, help="Trusted candidate ZIP, executed from a private hashed snapshot")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--evidence-dir", type=Path, help="New directory for original native evidence; no executable package retained")
    parser.add_argument("--source-lock-receipt", type=Path, help="Full checkout receipt checked against this candidate ZIP")
    args=parser.parse_args()
    if args.package is not None:
        check(os.name == "nt", "Run the portable mixed qualification on Windows")
        run_package(args.package, args.receipt, args.evidence_dir, args.source_lock_receipt)
    else:
        check(args.evidence_dir is None and args.source_lock_receipt is None,
              "Retained evidence requires --package; directory smoke has no ZIP identity")
        smoke(args.bundle,args.receipt)
