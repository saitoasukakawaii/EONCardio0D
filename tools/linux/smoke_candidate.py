"""Actual relocated Linux candidate browser smoke; short synthetic mixed job only."""
import argparse
import json
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect
from candidate import reopen, require
from native_download import verify_native_download, verify_offline_report

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from native_evidence import candidate_snapshot, read, retain
import standalone_smoke


def smoke(archive, receipt_path, evidence_dir=None, source_lock_receipt=None):
    require(sys.platform=="linux" and not receipt_path.exists(),"Linux only; new receipt required")
    require((evidence_dir is None)==(source_lock_receipt is None),
            "--evidence-dir and --source-lock-receipt must be supplied together")
    if evidence_dir is not None:
        require(not evidence_dir.exists() and not evidence_dir.is_symlink(),"new evidence directory required")
        standalone_evidence_dir=evidence_dir.with_name(evidence_dir.name+"-standalone")
        require(not standalone_evidence_dir.exists() and not standalone_evidence_dir.is_symlink(),
                "new standalone evidence directory required")
    with tempfile.TemporaryDirectory(prefix="EON relocated candidate ") as d:
        work=Path(d)
        root,package,manifest_id,manifest=reopen(archive,work/"private snapshot")
        env={k:v for k,v in os.environ.items() if not k.startswith(("EON_","PYTHON"))}
        env.update(EON_GUI_PYTHON=str(Path(sys.executable).resolve()),PATH="/usr/bin:/bin")
        captured = (candidate_snapshot(root, source_lock_receipt, manifest["platform"], Path(sys.executable).resolve())
                    if evidence_dir is not None else None)
        # Keep HTTP request/error logs off a pipe that nobody drains while
        # Chromium is running. A full stderr pipe can stall the server.
        server_log=(work/"server-stderr.log").open("w+b")
        try:
            process=subprocess.Popen([str(root/"START.sh"),"--no-browser","--port","0"],cwd=work,env=env,
                                     stdout=subprocess.PIPE,stderr=server_log)
        except Exception:
            server_log.close()
            raise
        try:
            first=queue.Queue()
            threading.Thread(target=lambda:first.put(process.stdout.readline()),daemon=True).start()
            line=first.get(timeout=30).decode("utf-8")
            match=re.search(r"http://127\.0\.0\.1:[0-9]+/",line)
            require(match,"candidate failed to start loopback GUI")
            base=match.group()
            standalone_capture=work/"standalone-http"
            standalone=standalone_smoke.run_http_smoke(base,standalone_capture)
            with sync_playwright() as pw:
                browser=pw.chromium.launch()
                page=browser.new_page(viewport={"width":1440,"height":1000})
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base+"home.html")
                expect(page.locator("#capability-rows tr")).to_have_count(6)
                expect(page.locator("#card-zero")).to_contain_text("已配置")
                expect(page.locator("#card-transient")).to_contain_text("已配置")
                expect(page.locator("#card-mixed")).to_contain_text("联合求解：已配置")
                page.get_by_role("link",name="进入套件交接页").click()
                expect(page.locator("#inverse-native-message")).to_contain_text("未启用")
                expect(page.locator("#med-mesh-status")).to_contain_text("未启用")
                expect(page.locator("#release-status")).to_contain_text("正式发布未验收")
                page.goto(base+"multiscale.html")
                expect(page.locator("#run")).to_be_enabled()
                page.locator("#run").click()
                expect(page.locator("#run-archive")).to_be_visible(timeout=180000)
                if page.locator("#run-archive").get_attribute("open") is None:
                    page.locator("#run-archive > summary").click()
                expect(page.locator("#run-report-export")).to_be_enabled(timeout=180000)
                with page.expect_download() as downloaded:
                    page.locator("#run-report-export").click()
                report_raw=read(downloaded.value.path())
                report=json.loads(report_raw)
                require(report["format"]=="eon-native-computation-report" and report["mode"]=="transient" and
                        report["native_completion"]["status"]=="completed","native completion receipt missing")
                audit=report["independent_transient_audit"]
                require(audit and audit["accepted_steps"]==report["native_completion"]["accepted_steps"] and audit["accepted_steps"]>0,
                        "native independent accepted-step audit missing")
                residual=max(j["max_abs_residual"] for j in audit["junctions"])
                require(math.isfinite(residual) and residual<1e-11,"native interface residual exceeds smoke gate")
                page.wait_for_timeout(150)
                with page.expect_download() as native:
                    page.get_by_role("link",name="下载完整原始证据 ZIP").click()
                native_path=native.value.path()
                verify_native_download(native_path,report)
                # A fresh context must reopen the exact original evidence
                # without consulting live jobs or dispatching a new solve.
                offline=browser.new_page(viewport={"width":1440,"height":1000})
                offline.on("pageerror",lambda e:errors.append(str(e)))
                offline_requests=[]
                offline.on("request",lambda req:offline_requests.append(req.url) if any(
                    route in req.url for route in ("/api/multiscale/jobs","/api/multiscale/campaign-jobs",
                                                   "/api/multiscale/studies")) else None)
                offline.goto(base+"multiscale.html")
                expect(offline.locator("#offline-evidence-open")).to_be_enabled()
                offline.once("dialog",lambda dialog:dialog.accept())
                offline.locator("#offline-evidence-file").set_input_files(native_path)
                expect(offline.locator("#offline-evidence-notice")).to_be_visible(timeout=60000)
                expect(offline.locator("#run-current")).to_contain_text(report["job_id"])
                expect(offline.locator("#run-current")).to_contain_text("离线原生证据")
                expect(offline.locator("#run-archive-open")).to_be_enabled()
                offline.locator("#run-archive-open").click()
                expect(offline.locator("#run-report-export")).to_be_enabled()
                with offline.expect_download() as reopened:
                    offline.locator("#run-report-export").click()
                offline_raw=read(reopened.value.path())
                offline_report=json.loads(offline_raw)
                verify_offline_report(report,offline_report)
                require(not offline_requests,"offline reopen accessed live job routes")
                require(not errors,"browser page errors: "+str(errors[:3]))
                if evidence_dir is not None:
                    retained=retain(evidence_dir, native_path, captured, package, report_raw, offline_raw)
                    standalone_retained=standalone_smoke.retain(
                        standalone_evidence_dir,standalone_capture,captured["inventory"],package)
                browser.close()
            result={"format":"eon-linux-gui-candidate-smoke","schema_version":1,
                    "platform":"linux-x86_64-ubuntu-24.04","package":package,"candidate_manifest":manifest_id,
                    "source_revisions":manifest["source_revisions"],"dependency_receipt":manifest["files"]["build-environment.txt"],
                    "browser_scope":"relocated home, opt-in suite defaults, mixed short native transient, original ZIP readback",
                    "standalone":standalone,
                    "native":{"job_id":report["job_id"],"accepted_steps":audit["accepted_steps"],
                              "max_interface_residual_m3":residual,"provenance":report["provenance"],
                              "offline_reopen":"original_identity_and_independent_audit_matched_no_live_job_request"},
                    "redistribution":"not_reviewed_no_binary_publication",
                    "scope":"host-dependent Linux short browser qualification; not full GUI, all-platform, external-suite or release acceptance"}
            if evidence_dir is not None:
                result["native_evidence"]=retained
                result["standalone_evidence"]=standalone_retained
        except Exception:
            server_log.seek(0,os.SEEK_END)
            server_log.seek(max(0,server_log.tell()-8192))
            print(server_log.read().decode("utf-8",errors="replace"),file=sys.stderr)
            raise
        finally:
            try:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
            finally:
                process.stdout.close()
                server_log.close()
    with receipt_path.open("x",encoding="utf-8") as stream:
        json.dump(result,stream,indent=2)
        stream.write("\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--evidence-dir",type=Path,help="New directory for original native evidence; no executable package retained")
    p.add_argument("--source-lock-receipt",type=Path,help="Full checkout receipt bound to the tested package")
    a=p.parse_args();smoke(a.archive,a.receipt,a.evidence_dir,a.source_lock_receipt)
