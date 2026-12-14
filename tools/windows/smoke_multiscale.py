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
import tempfile
import threading
import time
import urllib.request

from package_identity import run_bound_smoke


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def smoke(bundle, evidence_path=None):
    check(os.name == "nt", "Run the portable mixed qualification on Windows")
    with tempfile.TemporaryDirectory(prefix="eon-mixed-") as tmp:
        work = Path(tmp)
        app = work / "便携版 混合计算"
        shutil.copytree(bundle, app)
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
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def request(path, payload=None):
                data = json.dumps(payload).encode() if payload is not None else None
                req = urllib.request.Request(match.group() + path.lstrip("/"), data,
                                             {"Content-Type": "application/json"})
                with opener.open(req, timeout=20) as res:
                    return res.read()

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
            result = {"format":"eon-windows-mixed-smoke-receipt",
                      "scope":"relocated Windows short native transient qualification, not a release or literature claim",
                      "job_id":ident,"accepted_steps":receipt["accepted_steps"],"raw_fields_rows":len(fields),
                      "max_interface_residual_m3":max(abs(float(r["residual_m3"])) for r in rows),
                      "native_file_inventory":inventory,"provenance":job["summary"]["provenance"]}
            if evidence_path:
                evidence_path.write_text(json.dumps(result, indent=2),encoding="utf-8")
            print("Relocated Windows mixed bundle: compiler, solver, native receipt and interface audit OK", flush=True)
            return result
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            proc.stdout.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bundle", type=Path, help="Legacy directory smoke; no ZIP identity claim")
    source.add_argument("--package", type=Path, help="Trusted candidate ZIP, executed from a private hashed snapshot")
    parser.add_argument("--receipt", type=Path)
    args=parser.parse_args()
    if args.package is not None:
        check(os.name == "nt", "Run the portable mixed qualification on Windows")
        run_bound_smoke(args.package, smoke, args.receipt)
    else:
        smoke(args.bundle,args.receipt)
