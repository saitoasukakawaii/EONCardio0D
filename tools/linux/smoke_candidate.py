"""Actual relocated Linux candidate browser smoke; short synthetic mixed job only."""
import argparse
import hashlib
import io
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
import zipfile

from playwright.sync_api import sync_playwright, expect
from candidate import reopen, require


def smoke(archive, receipt_path):
    require(sys.platform=="linux" and not receipt_path.exists(),"Linux only; new receipt required")
    with tempfile.TemporaryDirectory(prefix="EON relocated candidate ") as d:
        work=Path(d)
        root,package,manifest_id,manifest=reopen(archive,work/"private snapshot")
        env={k:v for k,v in os.environ.items() if not k.startswith(("EON_","PYTHON"))}
        env.update(EON_GUI_PYTHON=str(Path(sys.executable).resolve()),PATH="/usr/bin:/bin")
        process=subprocess.Popen([str(root/"START.sh"),"--no-browser","--port","0"],cwd=work,env=env,
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            first=queue.Queue()
            threading.Thread(target=lambda:first.put(process.stdout.readline()),daemon=True).start()
            line=first.get(timeout=30).decode("utf-8")
            match=re.search(r"http://127\.0\.0\.1:[0-9]+/",line)
            require(match,"candidate failed to start loopback GUI")
            base=match.group()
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
                report=json.loads(Path(downloaded.value.path()).read_text(encoding="utf-8"))
                require(report["format"]=="eon-native-computation-report" and report["mode"]=="transient" and
                        report["native_completion"]["status"]=="completed","native completion receipt missing")
                audit=report["independent_transient_audit"]
                require(audit and audit["accepted_steps"]==report["native_completion"]["accepted_steps"] and audit["accepted_steps"]>0,
                        "native independent accepted-step audit missing")
                residual=max(j["max_abs_residual"] for j in audit["junctions"])
                require(math.isfinite(residual) and residual<1e-11,"native interface residual exceeds smoke gate")
                with page.expect_download() as native:
                    page.get_by_role("link",name="下载完整原始证据 ZIP").click()
                with zipfile.ZipFile(native.value.path()) as z:
                    inventory=report["native_file_inventory"]
                    require(set(z.namelist())==set(inventory)|{"native-computation-report.json"},"native ZIP inventory mismatch")
                    for name,entry in inventory.items():
                        raw=z.read(name)
                        require(len(raw)==entry["bytes"] and hashlib.sha256(raw).hexdigest()==entry["sha256"],
                                "original native file digest mismatch")
                require(not errors,"browser page errors: "+str(errors[:3]))
                browser.close()
            result={"format":"eon-linux-gui-candidate-smoke","schema_version":1,
                    "platform":"linux-x86_64-ubuntu-24.04","package":package,"candidate_manifest":manifest_id,
                    "source_revisions":manifest["source_revisions"],"dependency_receipt":manifest["files"]["build-environment.txt"],
                    "browser_scope":"relocated home, opt-in suite defaults, mixed short native transient, original ZIP readback",
                    "native":{"job_id":report["job_id"],"accepted_steps":audit["accepted_steps"],
                              "max_interface_residual_m3":residual,"provenance":report["provenance"]},
                    "redistribution":"not_reviewed_no_binary_publication",
                    "scope":"host-dependent Linux short browser qualification; not full GUI, all-platform, external-suite or release acceptance"}
        finally:
            process.terminate()
            process.wait(timeout=30)
            process.stdout.close()
            process.stderr.close()
    with receipt_path.open("x",encoding="utf-8") as stream:
        json.dump(result,stream,indent=2)
        stream.write("\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    a=p.parse_args();smoke(a.archive,a.receipt)
