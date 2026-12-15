"""Real loopback UI and browser gestures; optional native runner qualification."""
from contextlib import contextmanager
import csv
import io
import json
import os
import re
import time
import zipfile
import hashlib
from pathlib import Path
import tempfile
import threading
import unittest
from playwright.sync_api import sync_playwright, expect
from server import ModelServer

@contextmanager
def paced_download(page, **kwargs):
    # Chromium caps rapid downloads in one frame (10 per second).
    # Preserve real click/download assertions at a human-like cadence.
    page.wait_for_timeout(150)
    with page.expect_download(**kwargs) as event:
        yield event


def historical_zip_fixture(graph, job_id, pressure_offset=0):
    """Synthetic UI bytes only; never use this fixture as solver evidence."""
    config=json.loads(json.dumps(next(n for n in graph["nodes"] if n["type"]=="Network1D")["params"]["config"]))
    for vessel in config["network"]:vessel["label"]="tree__"+vessel["label"]
    manifest={"version":1,"domains":[{"dimension":"1d","config":config}],"junctions":[]}
    receipt={"status":"completed","mode":"transient","accepted_steps":1}
    encode=lambda obj:json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    rows=["time_s,domain,vessel,cell,x_m,pressure_pa,flow_m3_s,area_m2"]
    for t in [0,.004]:
        for vessel in config["network"]:
            for cell in range(vessel["M"]):
                rows.append(f'{t},0,{vessel["label"]},{cell},{(cell+.5)*vessel["L"]/vessel["M"]},{10000+pressure_offset+t*1000},1e-6,0.000028')
    members={"graph.json":encode(graph),"manifest.json":encode(manifest),"complete.json":encode(receipt),
        "fields.csv":("\n".join(rows)+"\n").encode(),"interfaces.csv":b"time_s,junction\n",
        "lumped.csv":b"time_s,domain,name,quantity,value_si\n","ledger.csv":b"time_s,domain\n","exchanges.csv":b"time_s,domain,port\n"}
    inventory={name:{"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()} for name,raw in members.items()}
    provenance={"source_graph_sha256":inventory["graph.json"]["sha256"],"manifest_sha256":inventory["manifest.json"]["sha256"],
        "completion_sha256":inventory["complete.json"]["sha256"],"runtime":{"compiler_sha256":"a"*64,"runner_sha256":"b"*64,"python_sha256":"c"*64}}
    report={"format":"eon-native-computation-report","schema_version":1,"job_id":job_id,"mode":"transient","converged":None,
        "manifest":manifest,"native_completion":receipt,"periodic_metadata":None,"provenance":provenance,
        "native_file_inventory":inventory,"retained_native_files":list(members)}
    members["native-computation-report.json"]=encode(report)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
        for name,raw in members.items():z.writestr(name,raw)
    return out.getvalue(),report


class MixedBrowser(unittest.TestCase):
    def test_historical_native_zip_read_only_and_exit_boundaries(self):
        """Real browser modes with synthetic hashes/curves; no native solve."""
        fixture=json.loads((Path(__file__).parent/"static/multiscale-imported_tree.json").read_text())
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch();page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];posts=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.on("request",lambda r:posts.append(r.url) if r.method=="POST" else None)
                    page.on("dialog",lambda dialog:dialog.accept())
                    page.route("**/api/multiscale",lambda route:route.fulfill(json={"available":True,"compiler_available":True,
                        "inverse_available":True,"global_available":True,"campaign_service_id":server.mixed_jobs.service_id}))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#run")).to_be_enabled()
                    current=page.evaluate("""async graph=>{
                        const {restoreGraph}=await import('/multiscale_model.js');
                        return restoreGraph(graph,await (await fetch('/multiscale-catalog.json')).json());
                    }""",fixture)
                    missing=json.loads(json.dumps(current))
                    del next(n for n in missing["nodes"] if n["type"]=="Network1D")["params"]["config"]["solver"]["couplingConservativeJunctions"]
                    false=json.loads(json.dumps(missing))
                    next(n for n in false["nodes"] if n["type"]=="Network1D")["params"]["config"]["solver"]["couplingConservativeJunctions"]=False
                    first,first_report=historical_zip_fixture(missing,"1"*32)
                    second,second_report=historical_zip_fixture(false,"2"*32,10)

                    def open_zip(raw):
                        page.locator("#offline-evidence-file").set_input_files({"name":"historical.zip","mimeType":"application/zip","buffer":raw})
                        expect(page.locator("#status")).to_contain_text("已打开历史只读证据")
                        expect(page.locator("#offline-evidence-notice")).to_contain_text("历史血管树只读视图")
                        expect(page.locator("#new")).to_be_enabled()

                    def saved_graph():
                        with paced_download(page) as download:page.locator("#save").click()
                        return json.loads(Path(download.value.path()).read_text())

                    open_zip(first)
                    for name in ["run","check","manifest","import-network","batch-open","plan-open","campaign-open","version-open","undo","redo","study-run"]:
                        expect(page.locator("#"+name)).to_be_disabled()
                    expect(page.locator("#study-workbench")).to_be_hidden()
                    self.assertEqual(saved_graph(),missing)
                    page.locator('.node[data-node-id="tree"] > b').dblclick()
                    details=page.locator("#vessel-details")
                    expect(details).to_be_visible()
                    details.locator("select").select_option("distal")
                    expect(details.locator("input:not([readonly])")).to_have_count(0)
                    expect(details.locator(".research-save")).to_be_hidden()
                    page.keyboard.press("Escape")
                    expect(page.locator("#tree-vessel")).to_be_enabled()
                    page.locator("#tree-vessel").select_option("distal")
                    expect(page.locator("#tree-apply")).to_be_disabled()
                    expect(page.locator("#tree-expand")).to_be_disabled()
                    for field in page.locator("#tree-parameters input").all():expect(field).to_be_disabled()
                    # Event handlers enforce the same mode if a stale control
                    # or a programmatic file selection reaches them.
                    page.evaluate("""async()=>{for(const id of ['run','check','manifest','study-run','undo','redo'])
                        await document.getElementById(id).onclick();}""")
                    page.locator("#network-file").set_input_files({"name":"new.json","mimeType":"application/json",
                        "buffer":json.dumps(next(n for n in current["nodes"] if n["type"]=="Network1D")["params"]["config"]).encode()})
                    expect(page.locator("#network-file")).to_have_value("")
                    self.assertEqual(saved_graph(),missing)
                    page.locator("#run-archive > summary").click()
                    with paced_download(page) as download:page.locator("#run-report-export").click()
                    report=json.loads(Path(download.value.path()).read_text())
                    self.assertEqual(report["provenance"],first_report["provenance"])
                    self.assertEqual(report["native_file_inventory"],first_report["native_file_inventory"])
                    self.assertIn("read-only historical network evidence",report["scope"])
                    expect(page.locator("#run-capture")).to_be_enabled()
                    page.locator("#run-capture").click()
                    expect(page.locator("#run-cases tr")).to_have_count(1)
                    open_zip(second)
                    self.assertEqual(saved_graph(),false)
                    expect(page.locator("#run-capture")).to_be_enabled()
                    page.locator("#run-capture").click()
                    expect(page.locator("#run-cases tr")).to_have_count(2)
                    page.locator("#run-compare").click()
                    expect(page.locator("#run-compare-plot polyline")).to_have_count(2)
                    with paced_download(page) as download:page.locator("#run-archive-export").click()
                    archive=Path(download.value.path()).read_bytes()
                    # A historical result archive is recognized by content;
                    # its filename does not turn it into an editable project.
                    page.locator("#run-archive-file").set_input_files({"name":"historical.eon","mimeType":"application/json","buffer":archive})
                    expect(page.locator("#run-archive-status")).to_contain_text("原始文件和计算真实性尚未独立核对")
                    expect(page.locator("#run")).to_be_disabled()
                    page.locator("#file").set_input_files({"name":"legacy.eon","mimeType":"application/json","buffer":json.dumps(false).encode()})
                    expect(page.locator("#file")).to_have_value("")
                    expect(page.locator("#status")).to_contain_text("couplingConservativeJunctions=true")
                    expect(page.locator("#run")).to_be_disabled()
                    self.assertEqual(saved_graph(),false)
                    # A validated new document is the only exit; the legacy
                    # graph must not survive through either history branch.
                    page.locator("#file").set_input_files({"name":"current.eon","mimeType":"application/json","buffer":json.dumps(current).encode()})
                    expect(page.locator("#file")).to_have_value("")
                    expect(page.locator("#run")).to_be_enabled()
                    expect(page.locator("#undo")).to_be_disabled();expect(page.locator("#redo")).to_be_disabled()
                    self.assertEqual(saved_graph(),current)
                    open_zip(first);page.locator("#new").click()
                    expect(page.locator(".node")).to_have_count(0)
                    expect(page.locator("#undo")).to_be_disabled();expect(page.locator("#redo")).to_be_disabled()
                    open_zip(first);page.locator("#preset").select_option("imported_tree");page.locator("#example").click()
                    expect(page.locator("#run")).to_be_enabled()
                    expect(page.locator("#undo")).to_be_disabled();expect(page.locator("#redo")).to_be_disabled()
                    self.assertEqual(saved_graph(),current)
                    # A refresh restores neither old physics nor an executable
                    # legacy baseline. Both supported handoff slots revalidate.
                    open_zip(first);page.reload()
                    expect(page.locator("#run")).to_be_enabled()
                    expect(page.locator(".node.network")).to_have_count(0)
                    for key in ["eon-multiscale-handoff-v1","eon-home-project-v1-mixed"]:
                        page.evaluate("""({key,graph})=>sessionStorage.setItem(key,JSON.stringify(key==='eon-multiscale-handoff-v1'?graph:
                            {schema_version:1,target:'mixed',created_ms:Date.now(),document:graph}))""",{"key":key,"graph":missing})
                        page.reload()
                        expect(page.locator("#status")).to_contain_text("couplingConservativeJunctions=true")
                        expect(page.locator(".node")).to_have_count(0)
                        expect(page.locator("#undo")).to_be_disabled();expect(page.locator("#redo")).to_be_disabled()
                        self.assertIsNone(page.evaluate("key=>sessionStorage.getItem(key)",key))
                    self.assertEqual(posts,[])
                    self.assertEqual(errors,[])
                    self.assertEqual(server.mixed_jobs.jobs,{})
                    browser.close()
            finally:server.shutdown();worker.join()

    def test_conservative_network_import_preserves_or_refuses_original_settings(self):
        """Real browser import gate only; never launch a native computation."""
        fixture=json.loads((Path(__file__).parent/"static/multiscale-imported_tree.json").read_text())
        config=next(n for n in fixture["nodes"] if n["type"]=="Network1D")["params"]["config"]
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page()
                    errors=[];posts=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.on("request",lambda r:posts.append(r.url) if r.method=="POST" else None)
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator("#new")).to_be_enabled()
                    page.locator("#new").click()
                    expect(page.locator(".node")).to_have_count(0)
                    page.locator("#network-file").set_input_files({
                        "name":"conservative.json","mimeType":"application/json",
                        "buffer":json.dumps(config).encode()})
                    expect(page.locator("#network-file")).to_have_value("")
                    expect(page.locator(".node.network")).to_have_count(1)
                    expect(page.locator('[data-port="n1"]')).to_have_count(1)
                    expect(page.locator('[data-port="n3"]')).to_have_count(1)
                    with paced_download(page) as download:
                        page.locator("#save").click()
                    accepted=json.loads(Path(download.value.path()).read_text())
                    self.assertEqual(accepted["nodes"][0]["params"]["config"],config)
                    for present,value in ((False,None),(True,False),(True,None),(True,0),(True,1),(True,"true")):
                        rejected=json.loads(json.dumps(config))
                        if present:rejected["solver"]["couplingConservativeJunctions"]=value
                        else:del rejected["solver"]["couplingConservativeJunctions"]
                        page.locator("#network-file").set_input_files({
                            "name":"legacy.json","mimeType":"application/json",
                            "buffer":json.dumps(rejected).encode()})
                        expect(page.locator("#network-file")).to_have_value("")
                        expect(page.locator("#status")).to_contain_text("couplingConservativeJunctions=true")
                        expect(page.locator("#status")).to_contain_text("迁移")
                        expect(page.locator(".node.network")).to_have_count(1)
                    legacy=json.loads(json.dumps(accepted))
                    del legacy["nodes"][0]["params"]["config"]["solver"]["couplingConservativeJunctions"]
                    page.locator("#file").set_input_files({
                        "name":"legacy.eon","mimeType":"application/json",
                        "buffer":json.dumps(legacy).encode()})
                    expect(page.locator("#file")).to_have_value("")
                    expect(page.locator("#status")).to_contain_text("couplingConservativeJunctions=true")
                    with paced_download(page) as download:
                        page.locator("#save").click()
                    self.assertEqual(json.loads(Path(download.value.path()).read_text()),accepted)
                    self.assertFalse(any("/api/run" in url or "/jobs" in url or "/api/transient/run" in url for url in posts))
                    self.assertEqual(errors,[])
                    browser.close()
            finally:
                server.shutdown();worker.join()

    def test_suite_local_handoff_and_unverified_release(self):
        """Local-only artifact verification: no solver execution or external service requests."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page()
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    base=f"http://127.0.0.1:{server.server_port}"
                    page.goto(base+"/home.html")
                    page.get_by_role("link",name="进入套件交接页").click()
                    expect(page.locator("#mesh-open")).to_have_attribute("href","http://127.0.0.1:8501/")
                    expect(page.locator("#medimage-open")).to_have_attribute("href","http://127.0.0.1:8502/")
                    raw=b"synthetic candidate bytes"
                    page.locator("#package-file").set_input_files({"name":"candidate.zip","mimeType":"application/zip","buffer":raw})
                    page.locator("#package-sha").fill(hashlib.sha256(raw).hexdigest())
                    page.locator("#verify-package").click()
                    expect(page.locator("#package-status")).to_contain_text("摘要匹配")
                    expect(page.locator("#release-status")).to_contain_text("正式发布未验收")
                    names=["graph.json","manifest.json","complete.json","interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv"]
                    inventory={name:{"bytes":1,"sha256":str(i)*64} for i,name in enumerate(names)}
                    receipt={"format":"eon-windows-mixed-smoke-receipt","schema_version":2,
                        "scope":"relocated Windows short native transient qualification, not a release or literature claim",
                        "job_id":"1"*32,"accepted_steps":2,"raw_fields_rows":10,"max_interface_residual_m3":1e-13,
                        "native_file_inventory":inventory,
                        "provenance":{"source_graph_sha256":inventory["graph.json"]["sha256"],
                            "manifest_sha256":inventory["manifest.json"]["sha256"],
                            "completion_sha256":inventory["complete.json"]["sha256"],
                            "runtime":{"compiler_sha256":"a"*64,"runner_sha256":"b"*64,"python_sha256":"c"*64}},
                        "package":{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"method":"extracted_from_hashed_private_snapshot"}}
                    def inspect_receipt(data):
                        page.locator("#smoke-file").set_input_files({"name":"smoke.json","mimeType":"application/json","buffer":json.dumps(data).encode()})
                        page.locator("#check-smoke").click()
                        expect(page.locator("#smoke-status")).to_contain_text("收据结构一致")
                    binding=page.locator("#release-rows tr").filter(has_text="冒烟收据与同一候选包绑定")
                    inspect_receipt(receipt)
                    expect(binding).to_contain_text("收据所述包与候选字节一致")
                    expect(page.locator("#release-status")).to_contain_text("正式发布未验收")
                    wrong={**receipt,"package":{**receipt["package"],"bytes":len(raw)+1}}
                    inspect_receipt(wrong)
                    expect(binding).to_contain_text("冒烟收据与候选包不一致")
                    legacy={k:v for k,v in receipt.items() if k not in ("schema_version","package")}
                    inspect_receipt(legacy)
                    expect(binding).to_contain_text("未验收")
                    page.locator("#package-sha").fill("0"*64)
                    expect(page.locator("#package-status")).to_contain_text("输入已改变")
                    page.locator("#verify-package").click()
                    expect(page.locator("#package-status")).to_contain_text("不一致")
                    self.assertFalse(errors,errors);self.assertEqual(server.mixed_jobs.jobs,{})
                    browser.close()
            finally:server.shutdown();worker.join()

    def test_case_campaign_seals_unaccepted_id(self):
        """Lost client POST, real seal endpoint and reload; no native solve."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    service=server.mixed_jobs.service_id;submitted=[]
                    page.route("**/api/multiscale",lambda route:route.fulfill(json={"available":True,"compiler_available":True,"inverse_available":False,"global_available":False,"campaign_service_id":service}))
                    def lost(route):
                        submitted.append(route.request.post_data_json)
                        route.fulfill(status=503,json={"error":"synthetic unaccepted POST"})
                    page.route("**/api/multiscale/campaign-jobs",lost)
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    page.locator("#campaign-open").click()
                    page.locator("#campaign-name").fill("unaccepted")
                    page.locator("#campaign-add").click()
                    page.locator("#campaign-run").click()
                    expect(page.locator("#campaign-rows")).to_contain_text("提交状态未知",timeout=20000)
                    expect(page.locator("#campaign-seal")).to_be_enabled()
                    page.once("dialog",lambda d:d.accept())
                    page.locator("#campaign-seal").click()
                    expect(page.locator("#campaign-rows")).to_contain_text("未接收 · 已封存")
                    expect(page.locator("#campaign-run")).to_be_disabled()
                    expect(page.locator("#campaign-reconnect")).to_be_disabled()
                    expect(page.locator("#campaign-remove")).to_be_enabled()
                    ident=submitted[0]["job_id"]
                    self.assertEqual(server.mixed_jobs.campaign_status(service,ident)["status"],"sealed")
                    self.assertEqual(server.mixed_jobs.jobs,{})
                    self.assertEqual(len(submitted),1)
                    page.reload()
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    page.locator("#campaign-open").click()
                    page.locator("#campaign-select").select_option("unaccepted")
                    expect(page.locator("#campaign-rows")).to_contain_text("恢复待核实")
                    page.locator("#campaign-reconnect").click()
                    expect(page.locator("#campaign-rows")).to_contain_text("未接收 · 已封存")
                    self.assertEqual(len(submitted),1)
                    self.assertEqual(server.mixed_jobs.jobs,{})
                    page.locator("#campaign-close").click()
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_case_campaign_submission_and_reconnect_ui(self):
        """Synthetic lost response, refresh and same-ID recovery; no numerical solve."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    service="a"*32;submitted=[];polls=[]
                    page.route("**/api/multiscale",lambda route:route.fulfill(json={"available":True,"compiler_available":True,"inverse_available":False,"global_available":False,"campaign_service_id":service}))
                    def submit(route):
                        request=route.request.post_data_json
                        submitted.append(request)
                        route.fulfill(status=503,json={"error":"synthetic lost POST response"})
                    def receipt(route):
                        request=submitted[0];ident=request["job_id"]
                        polls.append(route.request.url)
                        route.fulfill(json={"id":ident,"status":"completed","progress":"completed","error":"",
                            "campaign_receipt":{k:request[k] for k in ("service_id","job_id","graph_sha256")},
                            "summary":{"mode":"transient","native_file_inventory":{"manifest.json":{"bytes":1,"sha256":"b"*64}},
                                       "provenance":{"manifest_sha256":"b"*64,"source_graph_sha256":request["graph_sha256"]}}})
                    page.route("**/api/multiscale/campaign-jobs",submit)
                    page.route("**/api/multiscale/campaign-jobs/"+service+"/*",receipt)
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    def project():
                        with paced_download(page) as f:page.locator("#save").click()
                        return json.loads(Path(f.value.path()).read_text(encoding="utf-8"))
                    original=project()
                    page.locator("#campaign-open").click()
                    page.locator("#campaign-name").fill("baseline")
                    page.locator("#campaign-add").click()
                    page.locator("#campaign-run").click()
                    expect(page.locator("#campaign-rows")).to_contain_text("提交状态未知",timeout=20000)
                    expect(page.locator("#campaign-run")).to_be_disabled()
                    expect(page.locator("#campaign-reconnect")).to_be_enabled()
                    self.assertEqual(len(submitted),1)
                    self.assertEqual(json.loads(submitted[0]["graph_json"]),original)
                    ident=submitted[0]["job_id"]
                    journal=page.evaluate("JSON.parse(sessionStorage.getItem('eon-native-case-recovery-v1'))")
                    self.assertEqual(journal["receipts"][0]["receipt"]["job_id"],ident)
                    with paced_download(page) as recovery_file:page.locator("#campaign-export-recovery").click()
                    self.assertEqual(json.loads(Path(recovery_file.value.path()).read_text(encoding="utf-8")),journal)
                    page.reload()
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    page.locator("#campaign-open").click()
                    page.locator("#campaign-select").select_option("baseline")
                    expect(page.locator("#campaign-rows")).to_contain_text("恢复待核实")
                    expect(page.locator("#campaign-run")).to_be_disabled()
                    self.assertEqual(len(submitted),1);self.assertEqual(len(polls),0)
                    page.locator("#campaign-reconnect").click()
                    expect(page.locator("#campaign-rows")).to_contain_text("完成",timeout=20000)
                    expect(page.locator("#campaign-run")).to_be_disabled()
                    expect(page.locator("#campaign-reconnect")).to_be_disabled()
                    expect(page.locator("#campaign-rows a")).to_have_attribute("href","/api/multiscale/jobs/"+ident+"/evidence.zip")
                    self.assertEqual(len(submitted),1);self.assertTrue(polls[0].endswith(service+"/"+ident))
                    page.locator("#campaign-close").click()
                    self.assertEqual(project(),original)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_parameter_sweep_serial_queue_recovery(self):
        """Use a mocked native HTTP service; never run an extra numerical case."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    service="a"*32;submitted=[];polled=[]
                    page.route("**/api/multiscale",lambda route:route.fulfill(json={"available":True,"compiler_available":True,"inverse_available":False,"global_available":False,"campaign_service_id":service}))
                    def completed(request):
                        return {"id":request["job_id"],"status":"completed","campaign_receipt":{k:request[k] for k in ("service_id","job_id","graph_sha256")},
                            "summary":{"mode":"transient","native_file_inventory":{"manifest.json":{"bytes":1,"sha256":"b"*64}},
                                "provenance":{"manifest_sha256":"b"*64,"source_graph_sha256":request["graph_sha256"]}}}
                    def post(route):
                        request=route.request.post_data_json;submitted.append(request)
                        if len(submitted)==2:route.fulfill(status=503,json={"error":"synthetic lost POST response"})
                        else:route.fulfill(json=completed(request))
                    def get(route):
                        ident=route.request.url.rsplit("/",1)[-1];polled.append(ident)
                        route.fulfill(json=completed(next(r for r in submitted if r["job_id"]==ident)))
                    page.route("**/api/multiscale/campaign-jobs",post)
                    page.route("**/api/multiscale/campaign-jobs/"+service+"/*",get)
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    page.locator("#campaign-open").click()
                    page.get_by_text("单参数扫描 · 候选工况生成",exact=True).click()
                    page.locator("#campaign-sweep-kind").select_option("R")
                    page.locator("#campaign-sweep-field").select_option("R")
                    page.locator("#campaign-sweep-target").select_option(value=json.dumps(["inR",None],separators=(",",":")))
                    page.locator("#campaign-sweep-prefix").fill("scan")
                    page.locator("#campaign-sweep-values").fill(".11,.12,.13")
                    page.locator("#campaign-sweep-preview").click()
                    expect(page.locator("#campaign-sweep-rows tr")).to_have_count(3)
                    expect(page.locator("#campaign-sweep-add")).to_be_enabled()
                    page.locator("#campaign-sweep-add").click()
                    expect(page.locator("#campaign-rows tr")).to_have_count(3)
                    self.assertEqual(submitted,[])
                    page.once("dialog",lambda dialog:dialog.accept())
                    page.locator("#campaign-queue-run").click()
                    expect(page.locator("#campaign-status")).to_contain_text("已阻止",timeout=20000)
                    self.assertEqual(len(submitted),2)
                    expect(page.locator('#campaign-rows tr[data-case-name="scan-02"]')).to_contain_text("提交状态未知")
                    expect(page.locator('#campaign-rows tr[data-case-name="scan-03"]')).to_contain_text("未运行")
                    expect(page.locator("#campaign-queue-run")).to_be_disabled()
                    journal=page.evaluate("JSON.parse(sessionStorage.getItem('eon-native-case-recovery-v1'))")
                    self.assertEqual(len(journal["receipts"]),2)
                    page.reload()
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    page.locator("#campaign-open").click()
                    expect(page.locator("#campaign-queue-run")).to_be_disabled()
                    self.assertEqual(len(submitted),2)
                    for name in ("scan-01","scan-02"):
                        page.locator("#campaign-select").select_option(name)
                        page.locator("#campaign-reconnect").click()
                        expect(page.locator('#campaign-rows tr[data-case-name="'+name+'"]')).to_contain_text("完成")
                    expect(page.locator("#campaign-queue-run")).to_be_enabled()
                    self.assertEqual(len(submitted),2);self.assertEqual(len(polled),2)
                    page.once("dialog",lambda dialog:dialog.accept())
                    page.locator("#campaign-queue-run").click()
                    expect(page.locator("#campaign-status")).to_contain_text("队列 完成",timeout=20000)
                    self.assertEqual(len(submitted),3)
                    self.assertEqual(len({r["job_id"] for r in submitted}),3)
                    values=[next(n for n in json.loads(r["graph_json"])["nodes"] if n["id"]=="inR")["params"]["R"] for r in submitted]
                    self.assertEqual(values,[.11,.12,.13])
                    self.assertEqual(server.mixed_jobs.jobs,{})
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_case_campaign_definition_and_candidate_capture(self):
        """Capture distinct physical cases and restore/archive without running a solver."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#campaign-open")).to_be_enabled()
                    def project():
                        with paced_download(page) as f:page.locator("#save").click()
                        return json.loads(Path(f.value.path()).read_text(encoding="utf-8"))
                    original=project()
                    page.locator("#campaign-open").click()
                    page.locator("#campaign-name").fill("baseline")
                    page.locator("#campaign-add").click()
                    expect(page.locator("#campaign-rows tr")).to_have_count(1)
                    page.locator("#campaign-name").fill("duplicate")
                    page.locator("#campaign-add").click()
                    expect(page.locator("#campaign-status")).to_contain_text("相同物理工况")
                    page.locator("#campaign-close").click()
                    page.locator("#plan-open").click()
                    page.locator("#plan-type").select_option("R")
                    with paced_download(page) as template:page.locator("#plan-template").click()
                    import csv
                    import io
                    rows=list(csv.DictReader(io.StringIO(Path(template.value.path()).read_text(encoding="utf-8-sig"))))
                    for row in rows:
                        if row["node"]=="inR":row["value"]="0.15"
                    out=io.StringIO();writer=csv.DictWriter(out,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
                    page.locator("#plan-file").set_input_files({"name":"plan.csv","mimeType":"text/csv","buffer":out.getvalue().encode()})
                    expect(page.locator("#plan-summary")).to_contain_text("1/2")
                    page.locator("#plan-case-name").fill("variant")
                    page.locator("#plan-save-case").click()
                    expect(page.locator("#plan-status")).to_contain_text("候选已保存到工况库")
                    page.locator("#plan-close").click()
                    self.assertEqual(project(),original)
                    page.locator("#campaign-open").click()
                    expect(page.locator("#campaign-rows tr")).to_have_count(2)
                    with paced_download(page) as archive:page.locator("#campaign-export").click()
                    data=json.loads(Path(archive.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(data["format"],"eon-native-case-campaign")
                    self.assertEqual([c["name"] for c in data["cases"]],["baseline","variant"])
                    self.assertTrue(all(set(c)=={"name","workspace"} for c in data["cases"]))
                    page.locator("#campaign-select").select_option("variant")
                    page.locator("#campaign-restore").click()
                    changed=project()
                    self.assertEqual(next(n for n in changed["nodes"] if n["id"]=="inR")["params"]["R"],.15)
                    self.assertEqual(changed["edges"],original["edges"])
                    page.locator("#undo").click();self.assertEqual(project(),original)
                    page.locator("#campaign-open").click()
                    page.once("dialog",lambda d:d.accept())
                    page.locator("#campaign-file").set_input_files(archive.value.path())
                    expect(page.locator("#campaign-status")).to_contain_text("工况定义已导入")
                    expect(page.locator("#campaign-rows tr")).to_have_count(2)
                    expect(page.locator("#campaign-rows")).not_to_contain_text("完成")
                    page.locator("#campaign-close").click()
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_parameter_plan_csv_roundtrip_and_atomic_apply(self):
        """Real browser CSV handoff; native compile only, no new solve."""
        import csv
        import io
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#plan-open")).to_be_enabled()
                    page.locator("#preset").select_option("imported_tree")
                    page.locator("#example").click()
                    expect(page.locator('.node[data-node-id="tree"]')).to_have_count(1)
                    def project():
                        with paced_download(page) as f:page.locator("#save").click()
                        return json.loads(Path(f.value.path()).read_text(encoding="utf-8"))
                    original=project()
                    page.locator("#plan-open").click()
                    with paced_download(page) as template:page.locator("#plan-template").click()
                    rows=list(csv.DictReader(io.StringIO(Path(template.value.path()).read_text(encoding="utf-8-sig"))))
                    self.assertGreater(len(rows),2)
                    self.assertEqual(len({r["baseline_sha256"] for r in rows}),1)
                    wanted=[]
                    for row in rows:
                        if row["node"]=="inR" and row["key"]=="R":
                            row["value"]="0.15";wanted.append(row)
                        if row["node"]=="tree" and row["vessel"]=="distal" and row["key"]=="E":
                            row["value"]="820000";wanted.append(row)
                    self.assertEqual(len(wanted),2)
                    def upload(entries):
                        out=io.StringIO()
                        writer=csv.DictWriter(out,fieldnames=list(rows[0]))
                        writer.writeheader();writer.writerows(entries)
                        page.locator("#plan-file").set_input_files({"name":"plan.csv","mimeType":"text/csv","buffer":out.getvalue().encode("utf-8")})
                    bad=[dict(r) for r in wanted];bad[0]["expected"]="0.11"
                    upload(bad)
                    expect(page.locator("#plan-status")).to_contain_text("原始值")
                    expect(page.locator("#plan-apply")).to_be_disabled()
                    upload(wanted)
                    expect(page.locator("#plan-summary")).to_contain_text("2/2")
                    expect(page.locator("#plan-preview-rows tr")).to_have_count(2)
                    if server.mixed_jobs.compiler_available:
                        page.locator("#plan-native-check").click()
                        expect(page.locator("#plan-status")).to_contain_text("候选原生编译通过")
                    page.locator("#plan-apply").click()
                    expect(page.locator("#parameter-plan-dialog")).to_be_hidden()
                    updated=project()
                    self.assertEqual(next(n for n in updated["nodes"] if n["id"]=="inR")["params"]["R"],.15)
                    self.assertEqual(next(n for n in updated["nodes"] if n["id"]=="tree")["params"]["config"]["network"][1]["E"],820000)
                    self.assertEqual(updated["edges"],original["edges"])
                    page.locator("#plan-open").click()
                    upload(wanted)
                    expect(page.locator("#plan-status")).to_contain_text("基线 SHA-256")
                    expect(page.locator("#plan-apply")).to_be_disabled()
                    page.locator("#plan-close").click()
                    page.locator("#undo").click();self.assertEqual(project(),original)
                    page.locator("#redo").click();self.assertEqual(project(),updated)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_batch_parameter_preview_and_atomic_history(self):
        """Use an existing native tree template; compile-only, no additional solve."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator("#batch-open")).to_be_enabled()
                    page.locator("#preset").select_option("imported_tree")
                    page.locator("#example").click()
                    expect(page.locator('.node[data-node-id="tree"]')).to_have_count(1)
                    def project():
                        with paced_download(page) as f:page.locator("#save").click()
                        return json.loads(Path(f.value.path()).read_text(encoding="utf-8"))
                    original=project()
                    page.locator("#batch-open").click()
                    page.locator("#batch-kind").select_option("R")
                    page.locator("#batch-field").select_option("R")
                    expect(page.locator("#batch-targets tr")).to_have_count(2)
                    page.locator("#batch-select-all").click()
                    page.locator("#batch-value").fill("2")
                    page.locator("#batch-preview").click()
                    expect(page.locator("#batch-preview-rows tr")).to_have_count(2)
                    expect(page.locator("#batch-preview-summary")).to_contain_text("2/2")
                    page.locator("#batch-close").click()
                    self.assertEqual(project(),original)
                    page.locator("#batch-open").click()
                    page.locator("#batch-kind").select_option("R")
                    page.locator("#batch-field").select_option("R")
                    page.locator("#batch-select-all").click()
                    page.locator("#batch-value").fill("2")
                    page.locator("#batch-preview").click()
                    if server.mixed_jobs.compiler_available:
                        page.locator("#batch-native-check").click()
                        expect(page.locator("#batch-status")).to_contain_text("候选原生拓扑编译通过")
                    page.locator("#batch-apply").click()
                    expect(page.locator("#batch-dialog")).to_be_hidden()
                    updated=project()
                    self.assertEqual([n["params"]["R"] for n in updated["nodes"] if n["type"]=="R"],[.2,.4])
                    self.assertEqual(updated["edges"],original["edges"])
                    page.locator("#undo").click();self.assertEqual(project(),original)
                    page.locator("#redo").click();self.assertEqual(project(),updated)
                    page.locator("#batch-open").click()
                    page.locator("#batch-kind").select_option("Vessel1D")
                    page.locator("#batch-field").select_option("M")
                    page.locator("#batch-select-all").click()
                    page.locator("#batch-value").fill("1.025")
                    page.locator("#batch-preview").click()
                    expect(page.locator("#batch-status")).to_contain_text("不自动取整")
                    expect(page.locator("#batch-apply")).to_be_disabled()
                    page.locator("#batch-field").select_option("E")
                    page.locator("#batch-search").fill("distal")
                    expect(page.locator("#batch-targets tr")).to_have_count(1)
                    page.locator("#batch-select-all").click()
                    page.locator("#batch-operation").select_option("set")
                    page.locator("#batch-value").fill("800000")
                    page.locator("#batch-preview").click()
                    expect(page.locator("#batch-preview-summary")).to_contain_text("1/1")
                    page.locator("#batch-apply").click()
                    tree=next(n for n in project()["nodes"] if n["id"]=="tree")["params"]["config"]["network"]
                    self.assertEqual([v["E"] for v in tree],[700000,800000])
                    page.locator("#undo").click();self.assertEqual(project(),updated)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_unified_home_and_project_handoff(self):
        """Check real capability endpoint values and both native editor entry paths."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1280,"height":900})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    base=f"http://127.0.0.1:{server.server_port}"
                    page.goto(base+"/home.html")
                    expect(page.locator("#capability-rows tr")).to_have_count(6)
                    expect(page.locator("#capability-status")).to_contain_text("完成")
                    expected="已配置" if server.mixed_jobs.available else "未配置"
                    expect(page.locator('[data-capability="mixed"] td').last).to_have_text(expected)
                    graph=json.loads((Path(__file__).resolve().parent/"static/multiscale-example.json").read_text(encoding="utf-8"))
                    graph["nodes"][0]["x"]=75
                    workspace={"format":"eon-multiscale-workspace","schema_version":1,"graph":graph,
                               "layout":{"routing":"straight","groups":[]}}
                    page.locator("#home-file").set_input_files({"name":"mixed.eon","mimeType":"application/json",
                        "buffer":json.dumps(workspace).encode("utf-8")})
                    expect(page.locator("#file-status")).to_contain_text("结构检查通过")
                    page.locator("#file-open").click()
                    expect(page).to_have_url(base+"/multiscale.html")
                    expect(page.locator(".node")).to_have_count(len(graph["nodes"]))
                    with paced_download(page) as imported:page.locator("#save-workspace").click()
                    actual=json.loads(Path(imported.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(actual["format"],workspace["format"])
                    self.assertEqual(actual["layout"],workspace["layout"])
                    self.assertEqual(actual["graph"]["edges"],graph["edges"])
                    self.assertEqual([n["id"] for n in actual["graph"]["nodes"]],[n["id"] for n in graph["nodes"]])
                    self.assertEqual(actual["graph"]["nodes"][0]["x"],75)
                    for key,value in graph["settings"].items():
                        self.assertEqual(actual["graph"]["settings"][key],value)
                    self.assertIsNone(page.evaluate("sessionStorage.getItem('eon-home-project-v1-mixed')"))
                    # The same root remains the existing 0D editor, with one-shot handoff.
                    page.goto(base+"/home.html")
                    old={"version":1,"graph":{"settings":{"title":"old draft","hr":75,"steps_per_cycle":800,"max_cycles":80,"tol":1e-5},"nodes":[],"edges":[]}}
                    incoming={"version":1,"graph":{"settings":{**old["graph"]["settings"],"title":"new draft"},"nodes":[],"edges":[]}}
                    page.evaluate("(d)=>localStorage.setItem('eon-cardio0d-project-v1',JSON.stringify(d))",old)
                    page.locator("#home-file").set_input_files({"name":"zero.eon","mimeType":"application/json",
                        "buffer":json.dumps(incoming).encode("utf-8")})
                    expect(page.locator("#file-status")).to_contain_text("结构检查通过")
                    page.once("dialog",lambda dialog:dialog.accept())
                    page.locator("#file-open").click()
                    expect(page).to_have_url(base+"/")
                    expect(page.locator("#title")).to_have_text("new draft")
                    expect(page.locator("#undo")).to_be_enabled()
                    page.locator("#undo").click()
                    expect(page.locator("#title")).to_have_text("old draft")
                    page.goto(base+"/home.html")
                    page.locator("#home-file").set_input_files({"name":"unknown.json","mimeType":"application/json","buffer":b'{"version":99}'})
                    expect(page.locator("#file-open")).to_be_disabled()
                    expect(page.locator("#file-status")).to_contain_text("无法识别")
                    page.get_by_role("link",name="打开证据复核").click()
                    expect(page).to_have_url(base+"/evidence.html")
                    expect(page.locator("#evidence-verify")).to_be_disabled()
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_workbench(self):
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("link",name="0D–1D 工作台").click()
                    page.wait_for_selector(".node")
                    self.assertEqual(page.locator(".node").count(),5)
                    self.assertEqual(page.locator(".edge").count(),4)
                    expect(page.locator(".edge.mixed-interface")).to_have_count(2)
                    page.locator("#mixed-group").select_option(index=1)
                    expect(page.locator(".edge.interface-focus")).to_have_count(1)
                    expect(page.locator(".port.interface-focus")).to_have_count(2)
                    page.locator("#mixed-group").select_option(value="")
                    # Drag a new module from the palette, select/edit and delete.
                    page.get_by_role("button",name="1D · TaperedVessel1D",exact=True).drag_to(page.locator("#stage"),target_position={"x":280,"y":240})
                    expect(page.locator(".node")).to_have_count(6)
                    page.locator("#params label").filter(has_text="Rp").locator("input").fill("0.0029")
                    page.locator("#params label").filter(has_text="Rp").locator("input").press("Tab")
                    page.locator("#remove").click()
                    self.assertEqual(page.locator(".node").count(),5)
                    # Rewire with explicit two-port gestures.
                    rect=page.locator(".edge").first.evaluate("(el)=>{const r=el.getBoundingClientRect();return {x:(r.left+r.right)/2,y:(r.top+r.bottom)/2};}")
                    page.mouse.click(rect["x"],rect["y"])
                    self.assertEqual(page.locator(".edge.chosen").count(),1)
                    page.locator("#remove-edge").click()
                    self.assertEqual(page.locator(".edge").count(),3)
                    page.locator('[data-node="source"][data-port="p"]').click()
                    page.locator('[data-node="inR"][data-port="in"]').click()
                    self.assertEqual(page.locator(".edge").count(),4)
                    # Connection-list deletion works even when the wire is hidden by a node.
                    page.get_by_role("button",name="source:p ↔ inR:in",exact=True).click()
                    page.locator("#remove-edge").click()
                    self.assertEqual(page.locator(".edge").count(),3)
                    page.locator('[data-node="source"][data-port="p"]').click()
                    page.locator('[data-node="inR"][data-port="in"]').click()
                    self.assertEqual(page.locator(".edge").count(),4)
                    with paced_download(page) as dl:page.locator("#save").click()
                    self.assertEqual(dl.value.suggested_filename,"multiscale.eon")
                    page.locator("#new").click();self.assertEqual(page.locator(".node").count(),0)
                    page.locator("#file").set_input_files(dl.value.path())
                    expect(page.locator(".node")).to_have_count(5)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        expect(page.locator("#check")).to_be_enabled()
                        page.locator("#check").click()
                        expect(page.locator("#compile-summary")).to_contain_text("原生求解域 3")
                        expect(page.locator("#mixed-info")).to_contain_text("2 个已映射原生接口")
                        expect(page.locator("#manifest")).to_be_enabled()
                        with paced_download(page) as manifest:page.locator("#manifest").click()
                        self.assertEqual(manifest.value.suggested_filename,"multiscale-manifest.json")
                    if os.environ.get("EON_MULTISCALE_EXE"):
                        self.assertTrue(page.locator("#run").is_enabled())
                        page.locator("#run").click()
                        page.wait_for_selector('#links a[href$="fields.csv"]',timeout=180000)
                        expect(page.locator("#plot polyline").first).to_be_visible(timeout=15000)
                        self.assertIn("completed",page.locator("#status").inner_text())
                        page.locator("#mode").select_option("profile")
                        page.locator("#frame").press("ArrowRight")
                        self.assertGreater(page.locator("#plot polyline").count(),0)
                        page.locator("#show-lumped").click()
                        expect(page.locator("#plot polyline").first).to_be_visible()
                        # Reconstruct native interface and domain volume balances.
                        expect(page.locator("#coupling-audit")).to_be_visible(timeout=15000)
                        page.locator("#coupling-audit summary").click()
                        expect(page.locator("#audit-junctions tr").first).to_be_visible()
                        expect(page.locator("#audit-domains tr").first).to_be_visible()
                        expect(page.locator("#audit-ports tr").first).to_be_visible()
                        with paced_download(page) as audit_download:page.locator("#coupling-audit-export").click()
                        audit=json.loads(Path(audit_download.value.path()).read_text(encoding="utf-8"))
                        self.assertGreater(audit["accepted_steps"],0)
                        self.assertLess(max(j["max_abs_residual"] for j in audit["junctions"]),1e-11)
                        self.assertLess(max(d["max_abs_residual"] for d in audit["domains"]),1e-11)
                        self.assertLess(audit["max_reported_discrepancy_m3"],1e-16)
                        # Exact completed manifest, signed stepwise exchange, dual native profiles.
                        expect(page.locator("#mixed-info")).to_contain_text("本次原生求解 manifest")
                        expect(page.locator("#links a[href$=\"manifest.json\"]")).to_be_visible()
                        page.locator("#mixed-group").select_option(index=1)
                        expect(page.locator(".edge.interface-focus")).to_have_count(1)
                        expect(page.locator("#exchange-ports option")).to_have_count(2)
                        page.locator("#exchange-plot").click()
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        expect(page.locator("#exchange-info")).to_contain_text("有符号平均流量")
                        page.locator("#mode").select_option("joint")
                        expect(page.locator("#pressure-profile polyline")).to_have_count(1)
                        expect(page.locator("#flow-profile polyline")).to_have_count(1)
                        expect(page.locator("#plot")).to_be_hidden()
                        self.assertIsNotNone(page.locator("#plot").get_attribute("hidden"))
                        page.locator("#frame").press("ArrowRight")
                        expect(page.locator("#joint-profile")).to_be_visible()
                        page.locator("#mode").select_option("trace")
                        expect(page.locator("#joint-profile")).to_be_hidden()
                        expect(page.locator("#plot")).to_be_visible()
                        self.assertIsNone(page.locator("#plot").get_attribute("hidden"))
                        page.locator("#mode").select_option("joint")
                        expect(page.locator("#plot")).to_be_hidden()
                        page.locator("#exchange-plot").click()
                        expect(page.locator("#joint-profile")).to_be_hidden()
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        expect(page.locator("#plot")).to_be_visible()
                        page.locator("#mode").select_option("trace")
                        # Real native finite differences through the graphical study controls.
                        expect(page.locator("#study-workbench")).to_be_visible()
                        page.locator("#study-workbench > summary").click()
                        page.locator("#study-guide").click()
                        expect(page.locator("#onboarding-title")).to_contain_text("研究问题")
                        page.locator(".onboarding-steps button").nth(3).click()
                        expect(page.locator("#onboarding-description")).to_contain_text("中心差分")
                        page.keyboard.press("Escape")
                        page.get_by_role("checkbox",name="inR.R",exact=True).check()
                        option=page.locator("#study-channels option").filter(has_text="artery · pressure_pa · cell 0 [域").first
                        channel_value=option.get_attribute("value")
                        self.assertIsNotNone(channel_value)
                        page.locator("#study-channels").select_option(value=channel_value)
                        page.locator("#study-run").click()
                        expect(page.locator("#study-result-summary")).to_contain_text("局部敏感性分析完成",timeout=180000)
                        expect(page.locator("#study-sensitivity tr")).to_have_count(1)
                        study_link=page.locator('#study-downloads a[download="study_report.json"]')
                        report=page.request.get(study_link.evaluate("(a)=>a.href")).json()
                        self.assertEqual(report["native_evaluations"],2)
                        self.assertTrue(report["baseline_reused"])
                        self.assertGreater(report["sensitivity_columns"][0]["rms_normalized"],0)
                        self.assertEqual(report["local_rank"]["rank"],1)
                        expect(page.locator('.node[data-node-id="inR"] .study-mark')).to_be_visible()
                        expect(page.locator("#study-canvas")).to_be_visible()
                        page.locator("#study-canvas summary").click()
                        expect(page.locator("#study-canvas-rows tr")).to_have_count(1)
                        page.locator("#study-canvas-metric").select_option("channel")
                        expect(page.locator("#study-canvas-status")).to_contain_text("通道归一化 RMS")
                        page.locator('[data-study-parameter="inR.R"]').click()
                        expect(page.locator("#status")).to_contain_text("已定位研究参数 inR.R")
                        expect(page.locator('.node[data-node-id="inR"]')).to_have_class(re.compile("selected"))
                        if os.environ.get("EON_OPT_CALIBRATION"):
                            # Generate a distinct native synthetic target using the same topology.
                            # Never claim a reference experiment or clinical validation.
                            target_graph=json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))
                            next(n for n in target_graph["nodes"] if n["id"]=="inR")["params"]["R"]=.12
                            target_id=server.mixed_jobs.submit(target_graph)["id"]
                            deadline=time.monotonic()+180
                            while time.monotonic()<deadline:
                                target_state=server.mixed_jobs.get(target_id)
                                if target_state["status"] in ("completed","failed","cancelled"):break
                                time.sleep(.1)
                            self.assertEqual(target_state["status"],"completed",target_state)
                            raw=server.mixed_jobs.file(target_id,"fields.csv").decode("utf-8")
                            chan=report["series"][0]["channel"]
                            rows=[r for r in csv.DictReader(io.StringIO(raw)) if
                                  (r["domain"],r["vessel"],r["cell"])==(chan["domain"],chan["object"],chan["cell"])]
                            self.assertGreaterEqual(len(rows),2)
                            targets="channel,time_s,observed_si,sigma_si\n"+"\n".join("1,"+r["time_s"]+","+r["pressure_pa"]+",10" for r in rows)
                            page.locator("#study-mode").select_option("inverse")
                            page.locator("#study-target-csv").fill(targets)
                            page.locator("#study-run").click()
                            expect(page.locator("#study-result-summary")).to_contain_text("反演停止原因",timeout=300000)
                            result=page.request.get(study_link.evaluate("(a)=>a.href")).json()
                            self.assertEqual(result["mode"],"inverse")
                            self.assertTrue(result["eonopt_calibration_sha256"])
                            self.assertGreater(result["objective_initial"],0)
                            self.assertLess(result["objective_final"],.05*result["objective_initial"])
                            self.assertAlmostEqual(result["final_parameters"][0],.12,delta=.003)
                            expect(page.locator("#study-fit-summary")).to_contain_text("RMSE")
                            expect(page.locator("#study-chart-actions")).to_contain_text("逐时敏感性")
                            expect(page.locator("#study-chart-actions")).to_contain_text("标准化残差")
                            self.assertGreaterEqual(page.locator("#plot polyline").count(),3)
                            graph_link=page.locator('#study-downloads a[download="calibrated_graph.json"]')
                            candidate=page.request.get(graph_link.evaluate("(a)=>a.href")).json()
                            self.assertAlmostEqual(next(n for n in candidate["nodes"] if n["id"]=="inR")["params"]["R"],.12,delta=.003)
                            expect(page.locator("#study-apply")).to_be_enabled()
                            expect(page.locator("#study-change-rows tr")).to_have_count(1)
                            change=page.locator('[data-change-id="inR.R"]')
                            expect(change).to_be_checked()
                            change.uncheck()
                            expect(page.locator("#study-apply")).to_be_disabled()
                            change.check()
                            expect(page.locator("#study-apply")).to_be_enabled()
                            page.once("dialog",lambda dialog:dialog.accept())
                            page.locator("#study-apply").click()
                            expect(page.locator("#study-workbench")).to_be_hidden()
                    else:self.assertTrue(page.locator("#run").is_disabled())
                    # Real YAML import exposes actual terminal node IDs and retains graph.
                    page.locator("#new").click()
                    page.locator("#network-file").set_input_files({
                        "name":"tree.yaml","mimeType":"application/yaml",
                        "buffer":b"blood: {rho: 1060, mu: 0.004, sigma: 0.5}\nsolver: {Period: 0.8, Ccfl: 0.5, couplingConservativeJunctions: true}\nnetwork:\n  - {label: root, sn: 1, tn: 2, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, inlet: external}\n  - {label: distal, sn: 2, tn: 3, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, outletType: external}\n"})
                    expect(page.locator(".node.network")).to_have_count(1)
                    expect(page.locator('[data-port="n1"]')).to_have_count(1)
                    expect(page.locator('[data-port="n3"]')).to_have_count(1)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑检查失败")
                        expect(page.locator("#manifest")).to_be_disabled()
                    # Load the real closed-loop preset, cap at two beats,
                    # and check that completed-but-not-converged is explicit.
                    page.locator("#preset").select_option("periodic_closed_loop")
                    page.locator("#example").click()
                    expect(page.locator("#periodic-toggle")).to_have_value("periodic")
                    page.locator('[data-setting="max_cycles"]').fill("2")
                    page.locator('[data-setting="max_cycles"]').press("Tab")
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                    if os.environ.get("EON_MULTISCALE_EXE"):
                        page.locator("#run").click()
                        expect(page.locator("#periodic-summary")).to_contain_text("未收敛",timeout=180000)
                        expect(page.locator('#links a[download="periodic_previous.csv"]')).to_be_visible()
                        expect(page.locator("#plot polyline")).to_have_count(2,timeout=15000)
                        page.locator("#periodic-error").click()
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        # Native labels, rather than guessed graph module indexes.
                        lv=page.locator("#periodic-pv-node option").filter(has_text="LV [域").first
                        page.locator("#periodic-pv-node").select_option(value=lv.get_attribute("value"))
                        page.locator("#periodic-pv").click()
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        page.locator("#periodic-space").click()
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        # Native result-derived fixture tests the import/metric path, not literature reproduction.
                        page.locator("#reference-workbench > summary").click()
                        fixture=page.evaluate("""async () => {
                            const labels=await (await fetch(document.querySelector('[download="periodic_labels.csv"]').href)).text();
                            const channel=labels.trim().split(/\\r?\\n/)[0].split(",").indexOf("channel");
                            const csv=await (await fetch(document.querySelector('[download="periodic_last.csv"]').href)).text();
                            const rows=csv.trim().split(/\\r?\\n/).map(r=>r.split(","));
                            const head=rows.shift(), selected=document.querySelector("#periodic-channel");
                            const option=[...selected.options].find(o=>o.textContent.includes("pressure_pa")&&!o.textContent.includes("interface_pressure_pa")&&head.includes(o.value));
                            if(!option||channel<0)throw Error("Missing native pressure channel");
                            const col=head.indexOf(option.value), phase=head.indexOf("phase_s");
                            return {channel:option.value,csv:"phase_s,pressure_pa\\n"+rows.map(r=>r[phase]+","+r[col]).join("\\n")};
                        }""")
                        page.locator("#periodic-channel").select_option(fixture["channel"])
                        page.locator("#reference-file").set_input_files({"name":"native-fixture.csv","mimeType":"text/csv","buffer":fixture["csv"].encode()})
                        expect(page.locator("#reference-status")).to_contain_text("已加载")
                        page.locator("#reference-source").fill("synthetic native-output import fixture")
                        page.get_by_text("预先声明波形对照协议",exact=True).click()
                        for name,value in [("max_rmse","0"),("max_abs_error","0"),("min_sample_coverage","1"),("max_native_gap_s","0")]:
                            page.locator("#reference-limit-"+name).fill(value)
                        page.locator("#reference-freeze").click()
                        expect(page.locator("#reference-protocol-status")).to_contain_text("已冻结本次协议")
                        page.locator("#reference-compare").click()
                        expect(page.locator("#reference-metrics")).to_contain_text("RMSE 0.0000")
                        expect(page.locator("#reference-status")).to_contain_text("未收敛")
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        with paced_download(page) as report_download:page.locator("#reference-export").click()
                        report=json.loads(Path(report_download.value.path()).read_text(encoding="utf-8"))
                        self.assertFalse(report["converged"])
                        self.assertEqual(report["rmse"],0)
                        self.assertEqual(report["matched_samples"],report["reference_samples"])
                        self.assertEqual(report["reference"]["sha256"],hashlib.sha256(fixture["csv"].encode()).hexdigest())
                        self.assertEqual(report["max_native_interpolation_gap_s"],0)
                        self.assertEqual(report["declared_protocol_evaluation"]["status"],"diagnostic_only_nonconverged")
                        self.assertFalse(report["declared_protocol_evaluation"]["criteria_met"])
                        page.locator("#reference-offset").fill("10")
                        expect(page.locator("#reference-protocol-status")).to_contain_text("未冻结")
                        expect(page.locator("#reference-export")).to_be_disabled()
                        expect(page.locator("#reference-metrics")).to_be_empty()
                        expect(page.locator("#plot text").filter(has_text="参考数据")).to_have_count(0)
                        page.locator("#reference-compare").click()
                        expect(page.locator("#reference-status")).to_contain_text("重叠")
                        expect(page.locator("#reference-export")).to_be_disabled()
                        expect(page.locator("#wave-workbench")).to_be_visible()
                        page.locator("#wave-workbench summary").click()
                        expect(page.locator("#wave-status")).to_contain_text("未收敛末拍")
                        page.locator("#wave-speed").fill("5")
                        page.locator("#wave-speed-source").fill("browser test assumption")
                        page.locator("#wave-run").click()
                        expect(page.locator("#wave-pressure-plot polyline")).to_have_count(3)
                        expect(page.locator("#wave-status")).to_contain_text("未收敛末拍")
                        with paced_download(page) as wave_report:page.locator("#wave-export").click()
                        wave=json.loads(Path(wave_report.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(wave["mode"],"periodic")
                        self.assertFalse(wave["converged"])
                        self.assertGreaterEqual(len(wave["samples"]),3)
                        expect(page.locator("#flow-overlay")).to_be_visible()
                        page.locator("#flow-overlay summary").click()
                        expect(page.locator("#flow-overlay-status")).to_contain_text("未收敛末拍")
                        expect(page.locator("#flow-overlay-enable")).to_be_enabled()
                        page.locator("#flow-overlay-enable").check()
                        page.locator("#flow-overlay-frame").evaluate("el=>{el.value=el.max;el.dispatchEvent(new Event('input'))}")
                        expect(page.locator("#flow-overlay-status")).to_contain_text("相位区间")
                        self.assertGreater(page.locator("#flow-overlay-table tr").count(),0)
                        expect(page.locator("#field-overlay")).to_be_visible()
                        page.locator("#field-overlay summary").click()
                        expect(page.locator("#field-overlay-status")).to_contain_text("未收敛末拍")
                        page.locator("#field-overlay-enable").check()
                        expect(page.locator("#flow-overlay-enable")).not_to_be_checked()
                        self.assertGreater(page.locator(".native-cell-strip").count(),0)
                        expect(page.locator("#sync-results")).to_be_visible()
                        page.locator("#sync-results summary").click()
                        page.locator("#sync-enable").check()
                        expect(page.locator("#sync-status")).to_contain_text("未收敛末拍")
                        expect(page.locator("#field-overlay-enable")).to_be_checked()
                        expect(page.locator("#flow-overlay-enable")).to_be_checked()
                        expect(page.locator("#flow-overlay-frame")).to_be_disabled()
                        expect(page.locator("#field-overlay-frame")).to_be_disabled()
                        page.locator("#sync-frame").evaluate("el=>{el.value=el.max;el.dispatchEvent(new Event('input'))}")
                        self.assertEqual(page.locator("#field-overlay-frame").input_value(),page.locator("#flow-overlay-frame").input_value())
                        self.assertGreater(page.locator("#sync-table tr").count(),0)
                        page.locator("#sync-enable").uncheck()
                        expect(page.locator("#field-overlay-enable")).not_to_be_checked()
                        expect(page.locator("#flow-overlay-enable")).not_to_be_checked()
                        page.locator("#new").click()
                        expect(page.locator("#sync-results")).to_be_hidden()
                        expect(page.locator("#field-overlay")).to_be_hidden()
                        expect(page.locator(".native-cell-strip")).to_have_count(0)
                        expect(page.locator("#flow-overlay")).to_be_hidden()
                        expect(page.locator(".native-flow-arrow")).to_have_count(0)
                        expect(page.locator("#wave-workbench")).to_be_hidden()
                        expect(page.locator("#periodic-controls")).to_be_hidden()
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()
    def test_flat_symbols_and_native_probe_workbench(self):
        """Flat module graphics preserve port interactions; native probes share one time grid."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator(".node .module-glyph")).to_have_count(5)
                    self.assertEqual(page.locator(".node").first.evaluate("el => getComputedStyle(el).boxShadow"),"none")
                    expect(page.locator(".canvas-legend")).to_be_visible()
                    expect(page.locator(".edge.mixed-interface")).to_have_count(2)
                    expect(page.locator("#probe-workbench")).to_be_hidden()
                    if os.environ.get("EON_MULTISCALE_EXE"):
                        page.locator("#run").click()
                        expect(page.locator("#probe-workbench")).to_be_visible(timeout=180000)
                        expect(page.locator("#field-overlay")).to_be_visible()
                        page.locator("#field-overlay summary").click()
                        expect(page.locator("#field-overlay-enable")).to_be_enabled()
                        page.locator("#field-overlay-enable").check()
                        expect(page.locator('.native-cell-strip[data-field-vessel="artery"]')).to_have_count(1)
                        pressure_range=page.locator("#field-overlay-scale").inner_text()
                        self.assertIn("mmHg",pressure_range)
                        self.assertIn("全时段固定",pressure_range)
                        page.locator("#field-overlay-frame").evaluate("el=>{el.value=el.max;el.dispatchEvent(new Event('input'))}")
                        self.assertEqual(page.locator("#field-overlay-scale").inner_text(),pressure_range)
                        page.locator("#field-overlay-quantity").select_option("flow_m3_s")
                        expect(page.locator("#field-overlay-scale")).to_contain_text("mL/s")
                        expect(page.locator('.native-cell-strip[data-field-quantity="flow_m3_s"]')).to_have_count(1)
                        self.assertGreater(page.locator("#field-overlay-strip").evaluate("el=>el.width"),1)
                        page.locator("#field-joint-enable").check()
                        expect(page.locator("#field-joint")).to_be_visible()
                        expect(page.locator("#field-joint-values tr")).to_have_count(3)
                        page.locator("#field-joint-cell").select_option("0")
                        with paced_download(page) as joint_file:page.locator("#field-joint-export").click()
                        profile=json.loads(Path(joint_file.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(profile["format"],"eon-native-joint-profile")
                        self.assertEqual(profile["vessel"],"artery")
                        self.assertGreater(len(profile["rows"]),1)
                        self.assertTrue(all(row["area_m2"]>0 for row in profile["rows"]))
                        self.assertEqual(len(profile["rows"]),page.locator("#joint-strip-area_m2").evaluate("el=>el.width"))
                        raw=page.request.get(page.locator('#links a[download="fields.csv"]').evaluate("(a)=>a.href")).text()
                        expected=[row for row in csv.DictReader(io.StringIO(raw)) if row["vessel"]==profile["vessel"] and row["domain"]==profile["domain"] and float(row["time_s"])==profile["t_s"]]
                        self.assertEqual(len(expected),len(profile["rows"]))
                        for raw_row,row in zip(expected,profile["rows"]):
                            for key in ("x_m","pressure_pa","flow_m3_s","area_m2"):
                                self.assertEqual(float(raw_row[key]),row[key])
                        page.locator("#field-joint-enable").uncheck()
                        expect(page.locator("#flow-overlay")).to_be_visible()
                        page.locator("#flow-overlay summary").click()
                        expect(page.locator("#flow-overlay-table tr")).to_have_count(2)
                        page.locator("#flow-overlay-enable").check()
                        expect(page.locator("#field-overlay-enable")).not_to_be_checked()
                        expect(page.locator(".native-cell-strip")).to_have_count(0)
                        # Check signs against the exact raw exchange rows, not guessed wire direction.
                        flow_data=page.evaluate("""async () => {
                            const links=[...document.querySelectorAll('#links a')];
                            const get=async n=>await (await fetch(links.find(a=>a.download===n).href)).text();
                            return {manifest:JSON.parse(await get('manifest.json')),exchanges:await get('exchanges.csv')};
                        }""")
                        expected={}
                        for j in flow_data["manifest"]["junctions"]:
                            for p in j["ports"]:
                                d=flow_data["manifest"]["domains"][p["model"]]
                                if d["dimension"]!="1d":continue
                                node=d["ports"][p["port"]]
                                for v in d["config"]["network"]:
                                    if v.get("sn")==node and v.get("inlet")=="external":
                                        expected[(j["name"],str(p["model"]),str(p["port"]))]=v["label"]+":in"
                                    if v.get("tn")==node and v.get("outletType")=="external":
                                        expected[(j["name"],str(p["model"]),str(p["port"]))]=v["label"]+":out"
                        raw=list(csv.DictReader(io.StringIO(flow_data["exchanges"])))
                        t0=min(float(r["t0_s"]) for r in raw)
                        signs={expected[(r["junction"],r["domain"],r["port"])]:("in" if float(r["inward_volume_m3"])>0 else "out")
                               for r in raw if (r["junction"],r["domain"],r["port"]) in expected
                               and float(r["t0_s"])==t0 and float(r["inward_volume_m3"])!=0}
                        self.assertEqual(page.locator(".native-flow-arrow").evaluate_all(
                            "els=>Object.fromEntries(els.map(e=>[e.dataset.flowEndpoint,e.dataset.flowSign]))"),signs)
                        # Collapse a mixed subsystem without invalidating completed native evidence.
                        page.locator("#layout-workbench summary").click()
                        page.locator("#group-name").fill("入口子系统")
                        page.locator("#group-members").select_option(["inR","artery"])
                        page.locator("#group-create").click()
                        page.locator("#group-collapse").click()
                        expect(page.locator(".subsystem-proxy")).to_have_count(1)
                        expect(page.locator("#flow-overlay-table tr")).to_have_count(2)
                        self.assertEqual(page.locator(".native-flow-arrow").evaluate_all(
                            "els=>Object.fromEntries(els.map(e=>[e.dataset.flowEndpoint,e.dataset.flowSign]))"),
                            {k:v for k,v in signs.items() if k=="artery:out"})
                        page.locator(".proxy-expand").click()
                        expect(page.locator(".node")).to_have_count(5)
                        page.locator("#flow-overlay-enable").uncheck()
                        expect(page.locator("#sync-results")).to_be_visible()
                        page.locator("#sync-results summary").click()
                        page.locator("#sync-enable").check()
                        expect(page.locator("#field-overlay-enable")).to_be_checked()
                        expect(page.locator("#flow-overlay-enable")).to_be_checked()
                        expect(page.locator("#sync-status")).to_contain_text("精确匹配")
                        expect(page.locator("#field-overlay-frame")).to_be_disabled()
                        page.locator("#sync-frame").evaluate("el=>{el.value=el.max;el.dispatchEvent(new Event('input'))}")
                        expect(page.locator("#sync-status")).to_contain_text("端口平均区间")
                        expect(page.locator(".native-cell-strip")).to_have_count(1)
                        page.locator("#sync-enable").uncheck()
                        expect(page.locator("#flow-overlay-frame")).to_be_enabled()
                        expect(page.locator("#field-overlay-enable")).not_to_be_checked()
                        expect(page.locator(".native-flow-arrow")).to_have_count(0)
                        page.locator("#layout-group").select_option("group_1")
                        page.locator("#group-delete").click()
                        page.locator("#probe-workbench summary").click()
                        groups=page.locator("#probe-group option")
                        vessel=groups.filter(has_text="1D · artery").first
                        zero=groups.filter(has_text="0D ·").first
                        self.assertIsNotNone(vessel.get_attribute("value"))
                        page.locator("#probe-group").select_option(vessel.get_attribute("value"))
                        page.locator("#probe-cell").select_option(index=0)
                        page.locator("#probe-add").click()
                        page.locator("#probe-cell").select_option(index=1)
                        page.locator("#probe-add").click()
                        page.locator("#probe-compare").click()
                        expect(page.locator("#probe-plot polyline")).to_have_count(2)
                        expect(page.locator("#pwv-calculate")).to_be_enabled()
                        page.locator("#probe-group").select_option(zero.get_attribute("value"))
                        page.locator("#probe-add").click()
                        page.locator("#probe-compare").click()
                        expect(page.locator("#probe-plot polyline")).to_have_count(3)
                        expect(page.locator("#pwv-calculate")).to_be_disabled()
                        with paced_download(page) as report:page.locator("#probe-export").click()
                        doc=json.loads(Path(report.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(doc["quantity"],"pressure_pa")
                        self.assertEqual(doc["unit"],"mmHg")
                        self.assertEqual(len(doc["series"]),3)
                        self.assertEqual({s["source"] for s in doc["series"]},{"0d","1d"})
                        times=[[r["t"] for r in s["rows"]] for s in doc["series"]]
                        self.assertEqual(times[0],times[1]);self.assertEqual(times[0],times[2])
                        expect(page.locator("#wave-workbench")).to_be_visible()
                        page.locator("#wave-workbench summary").click()
                        expect(page.locator("#wave-density")).to_contain_text("manifest")
                        page.locator("#wave-speed").fill("5")
                        page.locator("#wave-speed-source").fill("browser test constant wave speed")
                        page.locator("#wave-run").click()
                        expect(page.locator("#wave-pressure-plot polyline")).to_have_count(3)
                        expect(page.locator("#wave-intensity-plot polyline")).to_have_count(3)
                        expect(page.locator("#wave-status")).to_contain_text("分解完成")
                        with paced_download(page) as wave_report:page.locator("#wave-export").click()
                        wave=json.loads(Path(wave_report.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(wave["method"],"constant_local_pressure_velocity_characteristic")
                        self.assertTrue(wave["diagnostic_only"])
                        self.assertEqual(wave["mode"],"transient")
                        self.assertEqual(wave["wave_speed_m_s"],5)
                        self.assertEqual(wave["probe"]["vessel"],"artery")
                        self.assertEqual(wave["samples"][0]["forward_pressure_change_pa"],0)
                        self.assertEqual(len(wave["intervals"]),len(wave["samples"])-1)
                        for sample in wave["samples"]:
                            self.assertAlmostEqual(sample["velocity_m_s"],sample["flow_m3_s"]/sample["area_m2"],places=12)
                        for row in wave["intervals"]:
                            self.assertGreaterEqual(row["intensity_forward_w_m2"],0)
                            self.assertLessEqual(row["intensity_backward_w_m2"],0)
                            self.assertAlmostEqual(row["intensity_net_w_m2"],row["intensity_forward_w_m2"]+row["intensity_backward_w_m2"],places=8)
                        page.locator("#wave-rate-kind").select_option("increment")
                        expect(page.locator("#wave-export")).to_be_disabled()
                        page.locator("#wave-run").click()
                        expect(page.locator("#wave-intensity-plot polyline")).to_have_count(3)
                        page.locator("#wave-speed").fill("0")
                        expect(page.locator("#wave-export")).to_be_disabled()
                        page.locator("#wave-run").click()
                        expect(page.locator("#wave-status")).to_contain_text("有限正值")
                        # A pure layout edit/undo preserves completed native results.
                        node=page.locator('.node[data-node-id="artery"]')
                        node.scroll_into_view_if_needed()
                        old=node.evaluate("el => [el.style.left, el.style.top]")
                        box=node.locator("b").bounding_box()
                        page.mouse.move(box["x"]+10,box["y"]+5)
                        page.mouse.down()
                        page.mouse.move(box["x"]+35,box["y"]+35,steps=5)
                        page.mouse.up()
                        self.assertNotEqual(node.evaluate("el => [el.style.left, el.style.top]"),old)
                        expect(page.locator("#probe-plot polyline")).to_have_count(3)
                        page.locator("#undo").click()
                        expect(page.locator("#status")).to_contain_text("仅布局变化")
                        self.assertEqual(node.evaluate("el => [el.style.left, el.style.top]"),old)
                        expect(page.locator("#probe-plot polyline")).to_have_count(3)
                        # A physics edit clears evidence; undo does not revive it.
                        node.locator("b").click()
                        page.locator('#params input[data-setting="E"]').fill("500000")
                        page.locator('#params input[data-setting="E"]').press("Tab")
                        expect(page.locator("#probe-workbench")).to_be_hidden()
                        page.locator("#undo").click()
                        expect(page.locator("#status")).to_contain_text("旧原生结果已清除")
                        expect(page.locator("#probe-workbench")).to_be_hidden()
                        page.locator("#new").click()
                        expect(page.locator("#wave-workbench")).to_be_hidden()
                        expect(page.locator("#wave-pressure-plot polyline")).to_have_count(0)
                        expect(page.locator("#probe-workbench")).to_be_hidden()
                        expect(page.locator("#probe-plot polyline")).to_have_count(0)
                    page.set_viewport_size({"width":390,"height":844})
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),400)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_canvas_navigation_and_named_versions(self):
        """The camera is display-only; named revision restores are explicit and undoable."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator(".node")).to_have_count(5)
                    with paced_download(page) as initial:page.locator("#save").click()
                    original=json.loads(Path(initial.value.path()).read_text(encoding="utf-8"))
                    page.locator("#version-open").click()
                    page.locator("#version-name").fill("baseline")
                    page.locator("#version-add").click()
                    expect(page.locator("#version-count")).to_contain_text("1/16")
                    page.locator("#version-close").click()
                    page.locator("#canvas-zoom-in").click()
                    expect(page.locator("#canvas-zoom-value")).to_have_text("125%")
                    expect(page.locator("#canvas-map [data-map-viewport]")).to_have_count(1)
                    expect(page.locator("#undo")).to_be_disabled()
                    # Wire geometry remains in logical coordinates, not scaled client pixels.
                    error=page.locator(".edge").first.evaluate("""el=>{
                        const stage=document.querySelector('#stage').getBoundingClientRect(),p=document.querySelector('[data-node="source"][data-port="p"]').getBoundingClientRect(),m=el.getPointAtLength(0);
                        return Math.hypot(m.x-(p.left+p.width/2-stage.left)/1.25,m.y-(p.top+p.height/2-stage.top)/1.25);
                    }""")
                    self.assertLess(error,1)
                    node=page.locator('.node[data-node-id="inR"]')
                    node.scroll_into_view_if_needed()
                    box=node.locator("b").bounding_box()
                    page.mouse.move(box["x"]+10,box["y"]+5);page.mouse.down()
                    page.mouse.move(box["x"]+35,box["y"]+30,steps=5);page.mouse.up()
                    node.locator("b").click()
                    page.locator('#params input[data-setting="R"]').fill("0.12")
                    page.locator('#params input[data-setting="R"]').press("Tab")
                    with paced_download(page) as changed:page.locator("#save").click()
                    edited=json.loads(Path(changed.value.path()).read_text(encoding="utf-8"))
                    r0=next(n for n in original["nodes"] if n["id"]=="inR")
                    r1=next(n for n in edited["nodes"] if n["id"]=="inR")
                    self.assertAlmostEqual(r1["x"]-r0["x"],20,delta=.5)
                    self.assertAlmostEqual(r1["y"]-r0["y"],20,delta=.5)
                    self.assertEqual(r1["params"]["R"],.12)
                    page.locator("#canvas-fit").click()
                    self.assertLessEqual(int(page.locator("#canvas-zoom-value").inner_text().rstrip("%")),100)
                    page.locator("#canvas-reset").click()
                    expect(page.locator("#canvas-zoom-value")).to_have_text("100%")
                    page.locator("#version-open").click()
                    page.locator("#version-select").select_option("revision_1")
                    expect(page.locator("#version-diff")).to_contain_text("物理参数/类型变化 1：inR")
                    expect(page.locator("#version-diff")).to_contain_text("移动模块 1：inR")
                    page.locator("#version-name").fill("edited")
                    page.locator("#version-add").click()
                    with paced_download(page) as archive:page.locator("#version-export").click()
                    saved=json.loads(Path(archive.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(len(saved["revisions"]),2)
                    page.locator("#version-select").select_option("revision_1")
                    page.locator("#version-restore").click()
                    expect(page.locator("#version-library")).to_be_hidden()
                    with paced_download(page) as restored:page.locator("#save").click()
                    self.assertEqual(json.loads(Path(restored.value.path()).read_text(encoding="utf-8")),original)
                    expect(page.locator("#undo")).to_be_enabled()
                    page.locator("#undo").click()
                    with paced_download(page) as undone:page.locator("#save").click()
                    self.assertEqual(json.loads(Path(undone.value.path()).read_text(encoding="utf-8")),edited)
                    page.locator("#version-open").click()
                    page.once("dialog",lambda d:d.accept())
                    page.locator("#version-file").set_input_files(archive.value.path())
                    expect(page.locator("#version-status")).to_contain_text("已导入版本库")
                    expect(page.locator("#version-count")).to_contain_text("2/16")
                    page.locator("#version-close").click()
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_nested_visual_subsystems(self):
        """A folded ancestor hides its child without changing either physical graph or child fold state."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator(".node")).to_have_count(5)
                    with paced_download(page) as plain:page.locator("#save").click()
                    original=json.loads(Path(plain.value.path()).read_text(encoding="utf-8"))
                    page.locator("#layout-workbench summary").click()
                    page.locator("#group-name").fill("child")
                    page.locator("#group-members").select_option(["inR","artery"])
                    page.locator("#group-create").click()
                    page.locator("#group-collapse").click()
                    expect(page.locator(".subsystem-proxy")).to_have_count(1)
                    page.locator("#group-name").fill("parent")
                    page.locator("#group-members").select_option(["source","inR","artery"])
                    page.locator("#group-create").click()
                    expect(page.locator(".layout-frame")).to_have_count(1)
                    page.locator("#group-collapse").click()
                    expect(page.locator(".subsystem-proxy")).to_have_count(1)
                    expect(page.locator('.subsystem-proxy[data-node-id="@group_2"]')).to_have_count(1)
                    expect(page.locator(".node")).to_have_count(3)
                    expect(page.locator(".edge")).to_have_count(2)
                    with paced_download(page) as folded:page.locator("#save-workspace").click()
                    doc=json.loads(Path(folded.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(doc["graph"],original)
                    self.assertTrue(all(g["collapsed"] for g in doc["layout"]["groups"]))
                    page.locator(".proxy-expand").click()
                    expect(page.locator('.subsystem-proxy[data-node-id="@group_1"]')).to_have_count(1)
                    expect(page.locator(".node")).to_have_count(4)
                    page.locator(".proxy-expand").click()
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator(".edge")).to_have_count(4)
                    page.locator("#undo").click()
                    expect(page.locator('.subsystem-proxy[data-node-id="@group_1"]')).to_have_count(1)
                    page.locator("#new").click()
                    page.locator("#file").set_input_files(folded.value.path())
                    expect(page.locator('.subsystem-proxy[data-node-id="@group_2"]')).to_have_count(1)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_flat_layout_groups_and_workspace(self):
        """Workspace grouping is visual-only; original native project format remains unchanged."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator(".edge")).to_have_count(4)
                    page.locator("#layout-workbench summary").click()
                    expect(page.locator("#routing-mode")).to_have_value("orthogonal")
                    with paced_download(page) as plain:page.locator("#save").click()
                    original=json.loads(Path(plain.value.path()).read_text(encoding="utf-8"))
                    page.locator("#group-name").fill("主动脉入口")
                    page.locator("#group-members").select_option(["inR","artery"])
                    page.locator("#group-create").click()
                    expect(page.locator(".layout-frame")).to_have_count(1)
                    expect(page.locator(".node.layout-member")).to_have_count(2)
                    node=page.locator('.node[data-node-id="artery"]')
                    other=page.locator('.node[data-node-id="inR"]')
                    node.scroll_into_view_if_needed()
                    coords=lambda n:n.evaluate("el => [parseFloat(el.style.left),parseFloat(el.style.top)]")
                    before=coords(node);other_before=coords(other)
                    box=node.locator("b").bounding_box()
                    page.mouse.move(box["x"]+10,box["y"]+5);page.mouse.down()
                    page.mouse.move(box["x"]+30,box["y"]+25,steps=5);page.mouse.up()
                    after=coords(node);other_after=coords(other)
                    self.assertNotEqual(after,before)
                    self.assertEqual([after[i]-before[i] for i in range(2)],
                                     [other_after[i]-other_before[i] for i in range(2)])
                    page.locator("#undo").click()
                    self.assertEqual(coords(node),before);self.assertEqual(coords(other),other_before)
                    expect(page.locator(".layout-frame")).to_have_count(1)
                    page.locator("#routing-mode").select_option("straight")
                    expect(page.locator("#routing-status")).to_contain_text("直线参考")
                    page.locator("#undo").click()
                    expect(page.locator("#routing-mode")).to_have_value("orthogonal")
                    with paced_download(page) as saved:page.locator("#save-workspace").click()
                    doc=json.loads(Path(saved.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(doc["format"],"eon-multiscale-workspace")
                    self.assertEqual(doc["graph"],original)
                    self.assertEqual(doc["layout"]["groups"][0]["members"],["inR","artery"])
                    page.locator("#new").click();expect(page.locator(".node")).to_have_count(0)
                    page.locator("#file").set_input_files(saved.value.path())
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator(".layout-frame")).to_have_count(1)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                    page.locator("#layout-group").select_option("group_1")
                    page.locator("#group-collapse").click()
                    expect(page.locator(".subsystem-proxy")).to_have_count(1)
                    expect(page.locator(".node")).to_have_count(4)
                    expect(page.locator(".edge")).to_have_count(3)
                    expect(page.locator(".proxy-port")).to_have_count(2)
                    expect(page.locator('.proxy-port[data-node="inR"][data-port="in"]')).to_have_count(1)
                    expect(page.locator('.proxy-port[data-node="artery"][data-port="out"]')).to_have_count(1)
                    with paced_download(page) as plain_folded:page.locator("#save").click()
                    self.assertEqual(json.loads(Path(plain_folded.value.path()).read_text(encoding="utf-8")),original)
                    with paced_download(page) as folded:page.locator("#save-workspace").click()
                    folded_doc=json.loads(Path(folded.value.path()).read_text(encoding="utf-8"))
                    self.assertTrue(folded_doc["layout"]["groups"][0]["collapsed"])
                    page.locator("#undo").click()
                    expect(page.locator(".node")).to_have_count(5)
                    page.locator("#redo").click()
                    expect(page.locator(".node")).to_have_count(4)
                    page.locator("#new").click()
                    page.locator("#file").set_input_files(folded.value.path())
                    expect(page.locator(".subsystem-proxy")).to_have_count(1)
                    page.locator(".proxy-expand").click()
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator(".edge")).to_have_count(4)
                    page.locator("#layout-group").select_option("group_1")
                    page.locator("#group-delete").click()
                    expect(page.locator(".layout-frame")).to_have_count(0)
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator(".edge")).to_have_count(4)
                    page.locator("#undo").click();expect(page.locator(".layout-frame")).to_have_count(1)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_case_library_and_graph_history(self):
        """Search evidence classes and undo graph changes without native computation."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator("#undo")).to_be_disabled()
                    expect(page.locator("#redo")).to_be_disabled()
                    page.locator("#case-library-open").click()
                    expect(page.locator("#case-library")).to_be_visible()
                    expect(page.locator(".case-entry")).to_have_count(8)
                    page.locator("#case-kind").select_option("literature_pending")
                    expect(page.locator(".case-entry")).to_have_count(1)
                    expect(page.locator('[data-load-case="boileau2015"]')).to_be_disabled()
                    expect(page.locator('.case-entry a').filter(has_text="数据集 DOI")).to_have_count(1)
                    page.locator("#case-kind").select_option("synthetic")
                    page.locator("#case-search").fill("直接储血")
                    expect(page.locator(".case-entry")).to_have_count(1)
                    page.locator('[data-load-case="direct_storage"]').click()
                    expect(page.locator("#case-library")).to_be_hidden()
                    expect(page.locator(".node")).to_have_count(4)
                    expect(page.locator("#status")).to_contain_text("不是文献复现")
                    page.locator("#undo").click()
                    expect(page.locator(".node")).to_have_count(5)
                    page.locator("#redo").click()
                    expect(page.locator(".node")).to_have_count(4)
                    page.locator('.node[data-node-id="supply"] b').click()
                    page.locator('#params input[data-setting="C"]').fill("1.25")
                    page.locator('#params input[data-setting="C"]').press("Tab")
                    page.locator("#undo").click()
                    page.locator('.node[data-node-id="supply"] b').click()
                    expect(page.locator('#params input[data-setting="C"]')).to_have_value("1")
                    page.locator("#redo").click()
                    page.locator('.node[data-node-id="supply"] b').click()
                    expect(page.locator('#params input[data-setting="C"]')).to_have_value("1.25")
                    page.locator("#remove").click()
                    expect(page.locator(".node")).to_have_count(3)
                    expect(page.locator(".edge")).to_have_count(2)
                    page.locator("#undo").click()
                    expect(page.locator(".node")).to_have_count(4)
                    expect(page.locator(".edge")).to_have_count(3)
                    page.locator("#palette .palette-item").filter(has_text="Vessel1D").first.click()
                    expect(page.locator(".node")).to_have_count(5)
                    expect(page.locator("#redo")).to_be_disabled()
                    page.locator("#undo").focus()
                    page.keyboard.press("Control+z")
                    expect(page.locator(".node")).to_have_count(4)
                    page.keyboard.press("Control+Shift+z")
                    expect(page.locator(".node")).to_have_count(5)
                    page.locator("#new").click()
                    expect(page.locator(".node")).to_have_count(0)
                    page.locator("#undo").click()
                    expect(page.locator(".node")).to_have_count(5)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_native_coupling_controls(self):
        """Explicit controls survive the project and reach the actual compiled runner."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    page.wait_for_selector(".node")
                    expect(page.locator("#coupling-enable")).not_to_be_checked()
                    page.locator("#coupling-enable").check()
                    page.locator("#coupling-solver").select_option("sparse_gmres")
                    page.locator('[data-setting="max_iterations"]').fill("32")
                    page.locator('[data-setting="max_iterations"]').press("Tab")
                    with paced_download(page) as exported:page.locator("#save").click()
                    doc=json.loads(Path(exported.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(doc["settings"]["coupling"]["linear_solver"],"sparse_gmres")
                    self.assertEqual(doc["settings"]["coupling"]["max_iterations"],32)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                        with paced_download(page) as manifest:page.locator("#manifest").click()
                        m=json.loads(Path(manifest.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(m["settings"]["coupling"],doc["settings"]["coupling"])
                    if os.environ.get("EON_MULTISCALE_EXE"):
                        page.locator("#run").click()
                        expect(page.locator('#links a[download="manifest.json"]')).to_be_visible(timeout=180000)
                        expect(page.locator("#native-telemetry")).to_contain_text("累计接受态 1D 子步")
                        expect(page.locator("#native-stage")).to_contain_text("结果收据核验")
                        m=page.request.get(page.locator('#links a[download="manifest.json"]').evaluate("(a)=>a.href")).json()
                        self.assertEqual(m["settings"]["coupling"],doc["settings"]["coupling"])
                        expect(page.locator("#native-locate")).to_be_disabled()
                    page.locator("#coupling-enable").uncheck()
                    expect(page.locator("#native-monitor")).to_be_hidden()
                    with paced_download(page) as legacy:page.locator("#save").click()
                    self.assertNotIn("coupling",json.loads(Path(legacy.value.path()).read_text(encoding="utf-8"))["settings"])
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    def test_tree_editor_and_direct_storage_configuration(self):
        """Edit the native tree without changing its ports, then expand with the compiler."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    page.wait_for_selector(".node")
                    page.locator("#preset").select_option("imported_tree")
                    page.locator("#example").click()
                    expect(page.locator(".node.network")).to_have_count(1)
                    page.locator(".node.network b").click()
                    expect(page.locator(".tree-preview svg")).to_be_visible()
                    page.locator("#tree-vessel").select_option("root")
                    expect(page.locator("#tree-geometry")).to_contain_text("6.0000")
                    page.locator('[data-tree-param="E"]').fill("500000")
                    page.locator("#tree-apply").click()
                    expect(page.locator("#status")).to_contain_text("内部血管 root 参数已更新")
                    expect(page.locator('[data-tree-param="E"]')).to_have_value("500000")
                    expect(page.locator('[data-port="n1"]')).to_have_count(1)
                    expect(page.locator('[data-port="n3"]')).to_have_count(1)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                        with paced_download(page) as before_download:page.locator("#manifest").click()
                        before=json.loads(Path(before_download.value.path()).read_text(encoding="utf-8"))
                    page.locator("#tree-expand").click()
                    expect(page.locator(".node.network")).to_have_count(0,timeout=20000)
                    expect(page.locator(".node")).to_have_count(6)
                    expect(page.locator(".edge")).to_have_count(5)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        expect(page.locator("#status")).to_contain_text("原生 manifest 完全一致")
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                        with paced_download(page) as after_download:page.locator("#manifest").click()
                        after=json.loads(Path(after_download.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(before,after)
                    path=Path(__file__).resolve().parent/"static/multiscale-direct_storage.json"
                    doc=json.loads(path.read_text(encoding="utf-8"))
                    doc["nodes"].append({"id":"init","type":"Junction","params":{"P_pa":10000},"x":80,"y":20})
                    doc["edges"].append({"a":{"node":"supply","port":"p"},"b":{"node":"init","port":"p"}})
                    page.locator("#file").set_input_files({"name":"storage.eon","mimeType":"application/json","buffer":json.dumps(doc).encode()})
                    expect(page.locator(".node")).to_have_count(5)
                    option=page.locator("#mixed-group option").filter(has_text="supply:p")
                    expect(option).to_have_count(1)
                    page.locator("#mixed-group").select_option(value=option.get_attribute("value"))
                    expect(page.locator("#storage-pressure")).to_contain_text("不一致")
                    page.locator("#storage-sync").click()
                    expect(page.locator("#storage-pressure")).to_contain_text("初压一致")
                    expect(page.locator("#storage-sync")).to_be_disabled()
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    @unittest.skipUnless(os.environ.get("EON_MULTISCALE_EXE") and os.environ.get("EON_OPT_DESIGN_CLI"),
                         "Native graph runner and EONOpt design CLI required")
    def test_imported_tree_global_study(self):
        """Real imported tree; small exploratory designs, not converged Sobol qualification."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("link",name="0D–1D 工作台").click()
                    page.wait_for_selector(".node")
                    page.locator("#preset").select_option("imported_tree")
                    page.locator("#example").click()
                    expect(page.locator(".node.network")).to_have_count(1)
                    page.locator(".node.network > b").click()
                    page.click("#tree-lab")
                    lab=page.locator(".artery-lab")
                    lab.get_by_label("波形单位").first.select_option("mL/s")
                    lab.get_by_label("n1 波形").fill("0,0\n0.004,1")
                    page.click("#tree-solve")
                    expect(lab.locator('[role=status]')).to_contain_text("最大区间容积余差",timeout=30000)
                    table=lab.get_by_role("table",name="试算端口统计")
                    expect(table).to_contain_text("n1 入口")
                    expect(table).to_contain_text("n3 出口")
                    with paced_download(page) as download:
                        lab.get_by_role("button",name="下载试算报告 (JSON)").click()
                    trial=json.loads(download.value.path().read_text(encoding="utf-8"))
                    self.assertEqual(trial["schema"],"eon.tree-wave.v1")
                    self.assertEqual(trial["request"]["waves"][0]["samples"][-1],[.004,1e-6])
                    self.assertEqual(len(list(csv.DictReader(io.StringIO(trial["csv"])))),100)
                    inlet,outlet=trial["summary"]["ports"]
                    self.assertEqual((inlet["port"],outlet["port"]),("n1","n3"))
                    self.assertAlmostEqual(inlet["axial_volume_m3"],2e-9,delta=1e-15)
                    self.assertLess(inlet["max_abs_imposed_mean_error_si"],1e-13)
                    self.assertLess(outlet["max_abs_imposed_mean_error_si"],1e-5)
                    lab.get_by_label("n1 波形").fill("0,0\n0.004,2")
                    expect(lab.locator(".artery-results")).to_be_empty()
                    lab.get_by_role("button", name="关闭").click()
                    page.locator("#run").click()
                    expect(page.locator("#study-workbench")).to_be_visible(timeout=180000)
                    page.locator("#study-workbench > summary").click()
                    page.locator("#study-param-filter").fill("tree/root")
                    expect(page.get_by_role("checkbox",name="tree/root.E",exact=True)).to_be_visible()
                    page.get_by_role("checkbox",name="tree/root.E",exact=True).check()
                    page.locator("#study-param-filter").fill("inR")
                    page.get_by_role("checkbox",name="inR.R",exact=True).check()
                    page.locator("#study-param-filter").fill("")
                    option=page.locator("#study-channels option").filter(has_text="tree__root · flow_m3_s · cell 0 [域").first
                    self.assertIsNotNone(option.get_attribute("value"))
                    page.locator("#study-channels").select_option(value=option.get_attribute("value"))
                    for mode,samples,expected in (("morris",2,6),("sobol",4,16)):
                        page.locator("#study-mode").select_option(mode)
                        page.locator("#study-samples").fill(str(samples))
                        expect(page.locator("#study-design-cost")).to_contain_text(str(expected)+" 个设计点")
                        page.locator("#study-budget").fill("3")
                        page.locator("#study-run").click()
                        expect(page.locator("#study-status")).to_contain_text("超出")
                        page.locator("#study-budget").fill(str(expected))
                        page.locator("#study-run").click()
                        expect(page.locator("#study-result-summary")).to_contain_text(
                            "Morris 全局筛选" if mode=="morris" else "Sobol/Jansen 全局敏感性",timeout=240000)
                        expect(page.locator("#study-global-table tr")).to_have_count(2)
                        link=page.locator('#study-downloads a[download="study_report.json"]')
                        response=page.request.get(link.evaluate("(a)=>a.href"))
                        self.assertTrue(response.ok)
                        report=response.json()
                        self.assertEqual(report["mode"],mode)
                        self.assertEqual(report["design_rows"],expected)
                        self.assertEqual(len(report["design_points"]),expected)
                        self.assertEqual(report["native_evaluations"]+report["cached_rows"],expected)
                        self.assertEqual(len(report["native_receipts"]),report["native_evaluations"])
                        self.assertEqual(set(report["parameter_names"]),{"tree/root.E","inR.R"})
                        self.assertTrue(report["eonopt_design_cli_sha256"])
                        self.assertEqual(report["statistics"][0]["status"],"computed")
                        expect(page.locator("#study-canvas-rows tr")).to_have_count(2)
                        expect(page.locator('.node[data-node-id="tree"] .study-mark')).to_be_visible()
                        if not page.locator("#study-canvas").evaluate("el=>el.open"):
                            page.locator("#study-canvas summary").click()
                        page.locator('[data-study-parameter="tree/root.E"]').click()
                        expect(page.locator("#tree-vessel")).to_have_value("root")
                        expect(page.locator("#study-apply")).to_be_disabled()
                        expect(page.locator('#study-downloads a[download="calibrated_graph.json"]')).to_have_count(0)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

    @unittest.skipUnless(os.environ.get("EON_MULTISCALE_EXE") and os.environ.get("EON_OPT_CALIBRATION"),
                         "Native runner and EONOpt calibration required")
    def test_inverse_campaign_native_holdout(self):
        """Two distinct native boundary conditions, synthetic observations only."""
        with tempfile.TemporaryDirectory() as d, ModelServer(0,Path(d)/"not-built") as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    page=browser.new_page(viewport={"width":1440,"height":1000})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("link",name="0D–1D 工作台").click()
                    page.wait_for_selector(".node")
                    preset=Path(__file__).resolve().parent/"static/multiscale-example.json"
                    def graph(pressure,resistance):
                        g=json.loads(preset.read_text(encoding="utf-8"))
                        next(n for n in g["nodes"] if n["id"]=="source")["params"]["P"]=pressure
                        next(n for n in g["nodes"] if n["id"]=="inR")["params"]["R"]=resistance
                        return g
                    def target(pressure):
                        ident=server.mixed_jobs.submit(graph(pressure,.12))["id"]
                        deadline=time.monotonic()+180
                        while time.monotonic()<deadline:
                            s=server.mixed_jobs.get(ident)
                            if s["status"] in ("completed","failed","cancelled"):break
                            time.sleep(.1)
                        self.assertEqual(s["status"],"completed",s)
                        rows=[r for r in csv.DictReader(io.StringIO(server.mixed_jobs.file(ident,"fields.csv").decode("utf-8")))
                              if r["vessel"]=="artery" and r["cell"]=="0"]
                        self.assertGreaterEqual(len(rows),2)
                        return "channel,time_s,observed_si,sigma_si\n"+"\n".join("1,"+r["time_s"]+","+r["pressure_pa"]+",10" for r in rows)
                    def baseline(pressure):
                        page.locator("#file").set_input_files({"name":"case.eon","mimeType":"application/json",
                            "buffer":json.dumps(graph(pressure,.1)).encode("utf-8")})
                        expect(page.locator("#file")).to_have_value("")
                        expect(page.locator("#study-workbench")).to_be_hidden()
                        expect(page.locator("#run")).to_be_enabled()
                        if pressure==80:
                            # Use the existing baseline solve through the campaign
                            # API, then reopen its result; do not add a solve.
                            page.locator("#campaign-open").click()
                            page.locator("#campaign-name").fill("retained-80")
                            page.locator("#campaign-add").click()
                            expect(page.locator("#campaign-run")).to_be_enabled()
                            page.locator("#campaign-run").click()
                            expect(page.locator("#campaign-rows")).to_contain_text("完成",timeout=180000)
                            expect(page.locator("#campaign-reopen")).to_be_enabled()
                            journal=page.evaluate("JSON.parse(sessionStorage.getItem('eon-native-case-recovery-v1'))")
                            original_id=journal["receipts"][0]["receipt"]["job_id"]
                            self.assertEqual(server.mixed_jobs.get(original_id)["status"],"completed")
                            before_jobs=set(server.mixed_jobs.jobs)
                            page.once("dialog",lambda d:d.accept())
                            page.locator("#campaign-reopen").click()
                            expect(page.locator("#campaign-dialog")).to_be_hidden(timeout=60000)
                            self.assertEqual(set(server.mixed_jobs.jobs),before_jobs)
                            expect(page.locator("#run-current")).to_contain_text(original_id)
                        else:
                            page.locator("#run").click()
                        expect(page.locator("#study-workbench")).to_be_visible(timeout=180000)
                        expect(page.locator("#run")).to_be_enabled()
                        if page.locator("#study-workbench").get_attribute("open") is None:
                            page.locator("#study-workbench > summary").click()
                        page.locator("#study-mode").select_option("inverse")
                        option=page.locator("#study-channels option").filter(has_text="artery · pressure_pa · cell 0 [域").first
                        page.locator("#study-channels").select_option(value=option.get_attribute("value"))
                        expect(page.locator("#run-archive")).to_be_visible()
                        if page.locator("#run-archive").get_attribute("open") is None:
                            page.locator("#run-archive > summary").click()
                        page.locator("#run-name").fill("baseline-"+str(pressure))
                        group=page.locator("#run-group option").filter(has_text="artery [域").first
                        page.locator("#run-group").select_option(value=group.get_attribute("value"))
                        page.locator("#run-cell").select_option("0")
                        page.locator("#run-quantity").select_option("pressure_pa")
                        page.locator("#run-capture").click()
                        expect(page.locator("#run-capture")).to_be_disabled()
                        # A second native quantity must reuse the same job, not submit a solve.
                        before_capture=set(server.mixed_jobs.jobs)
                        page.locator("#run-name").fill("duplicate-"+str(pressure))
                        expect(page.locator("#run-capture")).to_be_disabled()
                        page.locator("#run-name").fill("flow-"+str(pressure))
                        page.locator("#run-quantity").select_option("flow_m3_s")
                        expect(page.locator("#run-capture")).to_be_enabled()
                        page.locator("#run-capture").click()
                        expect(page.get_by_role("checkbox",name="纳入比较 flow-"+str(pressure),exact=True)).not_to_be_checked()
                        # Capture a second native axial cell from the same job.
                        page.locator("#run-name").fill("cell1-"+str(pressure))
                        page.locator("#run-cell").select_option("1")
                        page.locator("#run-quantity").select_option("pressure_pa")
                        expect(page.locator("#run-capture")).to_be_enabled()
                        page.locator("#run-capture").click()
                        expect(page.get_by_role("checkbox",name="纳入比较 cell1-"+str(pressure),exact=True)).not_to_be_checked()
                        self.assertEqual(set(server.mixed_jobs.jobs),before_capture)
                        with paced_download(page) as report_file:page.locator("#run-report-export").click()
                        native_report=json.loads(Path(report_file.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(native_report["format"],"eon-native-computation-report")
                        self.assertEqual(native_report["mode"],"transient")
                        self.assertEqual(native_report["native_completion"]["status"],"completed")
                        self.assertGreater(native_report["synchronization"]["matched_frames"],0)
                        self.assertEqual(len(native_report["provenance"]["runtime"]["runner_sha256"]),64)
                        self.assertEqual(set(native_report["native_file_inventory"]),set(native_report["retained_native_files"]))
                        self.assertEqual(native_report["native_file_inventory"]["graph.json"]["sha256"],native_report["provenance"]["source_graph_sha256"])
                        if pressure==80:
                            page.locator("#run-review-panel > summary").click()
                            page.locator("#run-review-job").select_option("current:"+native_report["job_id"])
                            page.locator("#run-review-global_budget_m3").fill("1e-6")
                            page.locator("#run-review-build").click()
                            expect(page.locator("#run-review-status")).to_contain_text("独立瞬态收支已按 manifest")
                            with paced_download(page) as review_file:page.locator("#run-review-export").click()
                            review=json.loads(Path(review_file.value.path()).read_text(encoding="utf-8"))
                            self.assertEqual(review["format"],"eon-native-diagnostic-review")
                            self.assertEqual(review["job_id"],native_report["job_id"])
                            self.assertEqual(review["provenance"],native_report["provenance"])
                            self.assertEqual(review["status_counts"]["within_declared_limit"]+review["status_counts"]["exceeds_declared_limit"],1)
                            self.assertGreater(review["status_counts"]["not_configured"],0)
                            page.locator("#run-review-global_budget_m3").fill("")
                            expect(page.locator("#run-review-export")).to_be_disabled()
                        if pressure==80:
                            # Reuse this completed run; do not launch another solver.
                            verify_page=browser.new_page(viewport={"width":1200,"height":900})
                            verify_page.goto(f"http://127.0.0.1:{server.server_port}/evidence.html")
                            verify_page.locator("#evidence-report").set_input_files(report_file.value.path())
                            inventory=native_report["native_file_inventory"]
                            expect(verify_page.locator("#evidence-table tr")).to_have_count(len(inventory))
                            # One ZIP download retains the exact original bytes even when
                            # the native job will later be evicted from the service.
                            with paced_download(page) as bundle:
                                page.get_by_role("link",name="下载完整原始证据 ZIP").click()
                            with zipfile.ZipFile(bundle.value.path()) as archive:
                                self.assertEqual(set(archive.namelist()),set(inventory)|{"native-computation-report.json"})
                                minimal=json.loads(archive.read("native-computation-report.json"))
                                self.assertEqual(minimal["job_id"],native_report["job_id"])
                                self.assertEqual(minimal["native_file_inventory"],inventory)
                                self.assertIsNone(minimal["independent_transient_audit"])
                                for name,entry in inventory.items():
                                    raw=archive.read(name)
                                    self.assertEqual(len(raw),entry["bytes"])
                                    self.assertEqual(hashlib.sha256(raw).hexdigest(),entry["sha256"])
                            # Reopen the same completed baseline from the
                            # local archive in a separate workbench. No jobs
                            # or native result URLs may be requested.
                            offline_page=browser.new_page(viewport={"width":1440,"height":1000})
                            offline_errors=[];offline_requests=[]
                            offline_page.on("pageerror",lambda e:offline_errors.append(str(e)))
                            offline_page.on("request",lambda r:offline_requests.append(r.url) if "/api/multiscale/jobs" in r.url or "/api/multiscale/campaign-jobs" in r.url or "/api/multiscale/studies" in r.url else None)
                            offline_page.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                            expect(offline_page.locator("#offline-evidence-open")).to_be_enabled()
                            before_jobs=set(server.mixed_jobs.jobs)
                            offline_page.once("dialog",lambda d:d.accept())
                            offline_page.locator("#offline-evidence-file").set_input_files(bundle.value.path())
                            expect(offline_page.locator("#offline-evidence-notice")).to_be_visible(timeout=60000)
                            expect(offline_page.locator("#run-current")).to_contain_text("离线原生证据")
                            expect(offline_page.locator("#run-current")).to_contain_text(native_report["job_id"])
                            expect(offline_page.locator("#study-workbench")).to_be_hidden()
                            expect(offline_page.locator("#links a")).to_have_count(0)
                            expect(offline_page.locator("#run")).to_be_enabled()
                            offline_page.locator("#run-archive-open").click()
                            with paced_download(offline_page) as off_report:offline_page.locator("#run-report-export").click()
                            local_report=json.loads(Path(off_report.value.path()).read_text(encoding="utf-8"))
                            self.assertEqual(local_report["result_source"],"offline_verified_native_evidence")
                            self.assertEqual(local_report["provenance"],native_report["provenance"])
                            self.assertEqual(local_report["native_file_inventory"],inventory)
                            self.assertEqual(local_report["native_completion"],native_report["native_completion"])
                            self.assertEqual(local_report["independent_transient_audit"],native_report["independent_transient_audit"])
                            self.assertEqual(set(server.mixed_jobs.jobs),before_jobs)
                            self.assertEqual(offline_requests,[])
                            self.assertFalse(offline_errors,offline_errors)
                            offline_page.close()
                            verify_page.locator("#evidence-zip").set_input_files(bundle.value.path())
                            expect(verify_page.locator("#evidence-source")).to_contain_text("已识别原生 ZIP")
                            expect(verify_page.locator("#evidence-table tr")).to_have_count(len(inventory))
                            verify_page.locator("#evidence-verify").click()
                            expect(verify_page.locator("#evidence-status")).to_contain_text("文件及完成元数据一致")
                            with paced_download(verify_page) as zip_receipt:
                                verify_page.locator("#evidence-export").click()
                            zip_verified=json.loads(Path(zip_receipt.value.path()).read_text(encoding="utf-8"))
                            self.assertEqual(zip_verified["input_kind"],"native_zip")
                            self.assertEqual(zip_verified["zip_sha256"],hashlib.sha256(Path(bundle.value.path()).read_bytes()).hexdigest())
                            self.assertEqual(zip_verified["matched_files"],len(inventory))
                            # Switch to the legacy individual-file mode: no stale ZIP receipt.
                            verify_page.locator("#evidence-report").set_input_files(report_file.value.path())
                            expect(verify_page.locator("#evidence-export")).to_be_disabled()
                            expect(verify_page.locator("#evidence-zip")).to_have_value("")
                            raw_files=[]
                            for name in inventory:
                                link=page.locator('#links a[download="'+name+'"]')
                                response=page.request.get(link.evaluate("a=>a.href"))
                                self.assertTrue(response.ok)
                                self.assertIn('filename="'+name+'"',response.headers.get("content-disposition",""))
                                raw_files.append({"name":name,"mimeType":"application/json" if name.endswith(".json") else "text/csv","buffer":response.body()})
                            verify_page.locator("#evidence-files").set_input_files(raw_files)
                            verify_page.locator("#evidence-verify").click()
                            expect(verify_page.locator("#evidence-status")).to_contain_text("文件及完成元数据一致")
                            with paced_download(verify_page) as receipt:verify_page.locator("#evidence-export").click()
                            verified=json.loads(Path(receipt.value.path()).read_text(encoding="utf-8"))
                            self.assertEqual(verified["matched_files"],len(inventory))
                            self.assertEqual(verified["job_id"],native_report["job_id"])
                            self.assertEqual(verified["matched_bytes"],sum(x["bytes"] for x in inventory.values()))
                            verify_page.locator("#evidence-files").set_input_files(raw_files[:-1])
                            verify_page.locator("#evidence-verify").click()
                            expect(verify_page.locator("#evidence-status")).to_contain_text("缺少文件")
                            expect(verify_page.locator("#evidence-export")).to_be_disabled()
                            verify_page.close()
                        with paced_download(page) as html_file:page.locator("#run-report-html").click()
                        html=Path(html_file.value.path()).read_text(encoding="utf-8")
                        self.assertIn("原生混合计算报告",html)
                        self.assertIn(native_report["provenance"]["manifest_sha256"],html)
                        self.assertNotIn("<script",html)
                    baseline(80)
                    held=target(80)
                    page.locator("#study-target-csv").fill(held)
                    page.locator("#study-current-data-id").fill("synthetic-held")
                    page.locator("#study-case-name").fill("held-80")
                    page.locator("#study-case-role").select_option("holdout")
                    page.locator("#study-capture").click()
                    expect(page.locator("#study-cases tr")).to_have_count(1)
                    baseline(85)
                    expect(page.locator("#run-cases tr")).to_have_count(6)
                    page.locator("#run-compare").click()
                    expect(page.locator("#run-compare-plot polyline")).to_have_count(2)
                    expect(page.locator("#run-compare-metrics tr")).to_have_count(1)
                    with paced_download(page) as comparison_file:page.locator("#run-comparison-export").click()
                    comparison=json.loads(Path(comparison_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(comparison["format"],"eon-native-run-comparison")
                    self.assertEqual(comparison["baseline_name"],"baseline-80")
                    self.assertEqual([c["name"] for c in comparison["cases"]],["baseline-80","baseline-85"])
                    self.assertGreater(comparison["metrics"][0]["rmse_si"],0)
                    # Reuse both archived native jobs for synchronized P/Q panels.
                    before_panels=set(server.mixed_jobs.jobs)
                    page.locator("#run-multi-panel > summary").click()
                    page.locator("#run-multi-build").click()
                    expect(page.locator("#run-multi-plots svg")).to_have_count(3)
                    expect(page.locator("#run-multi-plots polyline")).to_have_count(6)
                    expect(page.locator("#run-multi-values tr")).to_have_count(6)
                    expect(page.locator("#run-multi-metrics tr")).to_have_count(3)
                    expect(page.locator("#run-multi-frame")).to_be_enabled()
                    page.locator("#run-multi-frame").evaluate("(e)=>{e.value='1';e.dispatchEvent(new Event('input',{bubbles:true}));}")
                    expect(page.locator("#run-multi-time")).to_contain_text("样本 2/")
                    cursors=page.locator("#run-multi-plots .run-multi-cursor")
                    self.assertEqual(cursors.count(),3)
                    self.assertEqual(cursors.nth(0).get_attribute("x1"),cursors.nth(1).get_attribute("x1"))
                    self.assertEqual(cursors.nth(0).get_attribute("x1"),cursors.nth(2).get_attribute("x1"))
                    with paced_download(page) as panel_file:page.locator("#run-multi-export").click()
                    panel_report=json.loads(Path(panel_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(panel_report["format"],"eon-native-synchronized-panel-comparison")
                    self.assertEqual(panel_report["alignment"],"exact_shared_native_grid")
                    self.assertEqual([p["quantity"] for p in panel_report["panels"]],["pressure_pa","flow_m3_s","pressure_pa"])
                    self.assertEqual(panel_report["panels"][0]["metrics"],comparison["metrics"])
                    self.assertEqual(panel_report["selected_frame"]["sample_index"],1)
                    self.assertEqual(panel_report["selected_frame"]["t_s"],comparison["cases"][0]["rows"][1]["t"])
                    self.assertEqual(panel_report["selected_frame"]["observations"][0]["value_si"],comparison["cases"][0]["rows"][1]["value_si"])
                    self.assertEqual(set(server.mixed_jobs.jobs),before_panels)
                    page.locator("#run-spatial-panel > summary").click()
                    expect(page.locator("#run-spatial-target option")).to_have_count(1)
                    page.locator("#run-spatial-build").click()
                    expect(page.locator("#run-spatial-plot .native-spatial-point")).to_have_count(2)
                    expect(page.locator("#run-spatial-plot polyline")).to_have_count(0)
                    expect(page.locator("#run-spatial-rows tr")).to_have_count(2)
                    expect(page.locator("#run-spatial-status")).to_contain_text("2 个匹配原生单元")
                    with paced_download(page) as spatial_file:page.locator("#run-spatial-export").click()
                    spatial_report=json.loads(Path(spatial_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(spatial_report["format"],"eon-native-spatial-probe-comparison")
                    self.assertEqual(spatial_report["target"]["quantity"],"pressure_pa")
                    self.assertEqual([p["location"]["cell"] for p in spatial_report["probes"]],["0","1"])
                    self.assertLess(spatial_report["probes"][0]["location"]["x_m"],spatial_report["probes"][1]["location"]["x_m"])
                    self.assertEqual(spatial_report["probes"][0]["metrics"],comparison["metrics"])
                    self.assertEqual(spatial_report["probes"][0]["cases"],comparison["cases"])
                    self.assertEqual(spatial_report["displayed_metric"],"rmse_si")
                    # Research downloads reuse the same completed archives.
                    for prefix,expected_metrics,expected_samples in [
                        ("run-comparison",1,2*len(comparison["cases"][0]["rows"])),
                        ("run-multi",3,6*len(comparison["cases"][0]["rows"])),
                        ("run-spatial",2,4*len(comparison["cases"][0]["rows"]))
                    ]:
                        with paced_download(page) as metrics_file:
                            page.locator("#"+prefix+"-metrics-csv").click()
                        metric_rows=list(csv.DictReader(io.StringIO(Path(metrics_file.value.path()).read_text(encoding="utf-8"))))
                        self.assertEqual(len(metric_rows),expected_metrics)
                        self.assertTrue(all(row["baseline_job_id"]==comparison["baseline_job_id"] for row in metric_rows))
                        with paced_download(page) as sample_file:
                            page.locator("#"+prefix+"-samples-csv").click()
                        sample_rows=list(csv.DictReader(io.StringIO(Path(sample_file.value.path()).read_text(encoding="utf-8"))))
                        self.assertEqual(len(sample_rows),expected_samples)
                        self.assertTrue(all(row["sample_kind"]=="original_native_observation" for row in sample_rows))
                    for prefix,label in [("run-multi","选择的原生采样帧"),("run-spatial","不代表全血管误差")]:
                        with paced_download(page) as research_html:
                            page.locator("#"+prefix+"-html").click()
                        report_text=Path(research_html.value.path()).read_text(encoding="utf-8")
                        self.assertIn(label,report_text)
                        self.assertNotIn("<script",report_text)
                    page.locator("#run-manifest-panel > summary").click()
                    page.locator("#run-manifest-response").select_option("multi")
                    page.locator("#run-manifest-build").click()
                    expect(page.locator("#run-manifest-summary tr")).to_have_count(1)
                    expect(page.locator("#run-manifest-metrics tr")).to_have_count(3)
                    expect(page.locator("#run-manifest-status")).to_contain_text("已关联现有响应指标")
                    with paced_download(page) as config_file:page.locator("#run-manifest-export").click()
                    config_report=json.loads(Path(config_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(config_report["format"],"eon-native-manifest-response-comparison")
                    self.assertEqual(config_report["baseline"]["job_id"],comparison["baseline_job_id"])
                    candidate=config_report["candidates"][0]
                    self.assertTrue(candidate["native_structure_matched"])
                    self.assertTrue(candidate["graph_digest_changed"])
                    self.assertTrue(candidate["manifest_digest_changed"])
                    self.assertTrue(candidate["runtime_equal"])
                    self.assertGreater(len(candidate["changes"]),0)
                    self.assertEqual(candidate["response_metrics"][0]["rmse_si"],comparison["metrics"][0]["rmse_si"])
                    self.assertEqual(set(server.mixed_jobs.jobs),before_panels)
                    page.locator("#run-spatial-metric").select_option("bias_si")
                    expect(page.locator("#run-spatial-plot")).to_contain_text("Bias")
                    expect(page.locator("#run-spatial-plot .native-spatial-point")).to_have_count(2)
                    self.assertEqual(set(server.mixed_jobs.jobs),before_panels)
                    # Change the comparison subset and baseline without losing
                    # the archived cases or launching another native solve.
                    first_id,second_id=[c["job_id"] for c in comparison["cases"]]
                    page.get_by_role("checkbox",name="纳入比较 baseline-80",exact=True).uncheck()
                    expect(page.locator("#run-multi-export")).to_be_disabled()
                    expect(page.locator("#run-multi-plots svg")).to_have_count(0)
                    expect(page.locator("#run-spatial-export")).to_be_disabled()
                    expect(page.locator("#run-spatial-metrics-csv")).to_be_disabled()
                    expect(page.locator("#run-multi-samples-csv")).to_be_disabled()
                    expect(page.locator("#run-manifest-export")).to_be_disabled()
                    expect(page.locator("#run-manifest-changes tr")).to_have_count(0)
                    expect(page.locator("#run-spatial-plot .native-spatial-point")).to_have_count(0)
                    expect(page.locator("#run-cases tr")).to_have_count(6)
                    expect(page.locator("#run-compare")).to_be_disabled()
                    expect(page.locator("#run-comparison-export")).to_be_disabled()
                    page.get_by_role("checkbox",name="纳入比较 baseline-80",exact=True).check()
                    page.locator("#run-baseline").select_option(label="baseline-85 · "+second_id[:8])
                    expect(page.locator("#run-comparison-export")).to_be_disabled()
                    page.locator("#run-compare").click()
                    with paced_download(page) as reversed_file:page.locator("#run-comparison-export").click()
                    reversed_comparison=json.loads(Path(reversed_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(reversed_comparison["baseline_job_id"],second_id)
                    self.assertEqual([c["job_id"] for c in reversed_comparison["cases"]],[second_id,first_id])
                    self.assertAlmostEqual(reversed_comparison["metrics"][0]["bias_si"],-comparison["metrics"][0]["bias_si"])
                    self.assertAlmostEqual(reversed_comparison["metrics"][0]["rmse_si"],comparison["metrics"][0]["rmse_si"])
                    self.assertEqual([s["job_id"] for s in reversed_comparison["archive_sources"]],[second_id,first_id])
                    page.locator("#run-baseline").select_option(label="baseline-80 · "+first_id[:8])
                    expect(page.locator("#run-comparison-export")).to_be_disabled()
                    page.get_by_role("checkbox",name="纳入比较 flow-80",exact=True).check()
                    expect(page.get_by_role("checkbox",name="纳入比较 baseline-80",exact=True)).not_to_be_checked()
                    page.locator("#run-compare").click()
                    expect(page.locator("#run-comparison-export")).to_be_disabled()
                    expect(page.locator("#run-archive-status")).to_contain_text("物理量")
                    page.get_by_role("checkbox",name="纳入比较 flow-85",exact=True).check()
                    expect(page.get_by_role("checkbox",name="纳入比较 baseline-85",exact=True)).not_to_be_checked()
                    page.locator("#run-baseline").select_option(label="flow-80 · "+first_id[:8])
                    page.locator("#run-compare").click()
                    with paced_download(page) as flow_file:page.locator("#run-comparison-export").click()
                    flow_comparison=json.loads(Path(flow_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(flow_comparison["quantity"],"flow_m3_s")
                    self.assertEqual([c["name"] for c in flow_comparison["cases"]],["flow-80","flow-85"])
                    self.assertEqual([c["job_id"] for c in flow_comparison["cases"]],[first_id,second_id])
                    page.get_by_role("checkbox",name="纳入比较 baseline-80",exact=True).check()
                    page.get_by_role("checkbox",name="纳入比较 baseline-85",exact=True).check()
                    page.locator("#run-baseline").select_option(label="baseline-80 · "+first_id[:8])
                    page.locator("#run-alignment").select_option("linear")
                    expect(page.locator("#run-comparison-export")).to_be_disabled()
                    page.locator("#run-align-overlap").click()
                    max_gap=max(b["t"]-a["t"] for case in comparison["cases"] for a,b in zip(case["rows"],case["rows"][1:]))
                    page.locator("#run-align-gap").fill(str(max_gap*1.01))
                    page.locator("#run-compare").click()
                    expect(page.locator("#run-archive-status")).to_contain_text("时间加权 SI 积分")
                    with paced_download(page) as aligned_file:page.locator("#run-comparison-export").click()
                    aligned=json.loads(Path(aligned_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(aligned["alignment"],"piecewise_linear_common_window")
                    self.assertEqual(aligned["cases"],comparison["cases"])
                    self.assertGreater(aligned["metrics"][0]["rmse_si"],0)
                    expect(page.locator("#run-comparison-html")).to_be_enabled()
                    try:
                        with paced_download(page) as printable:
                            page.locator("#run-comparison-html").click()
                        html=Path(printable.value.path()).read_text(encoding="utf-8")
                    except Exception as exc:
                        self.fail("Aligned HTML download failed: "
                                  +page.locator("#run-archive-status").inner_text()
                                  +"; page errors="+repr(errors)+"; "+str(exc))
                    self.assertIn("共同窗口时间加权比较",html)
                    self.assertIn("原生采样覆盖",html)
                    self.assertNotIn("<script",html)
                    with paced_download(page) as archive_file:page.locator("#run-archive-export").click()
                    archive=json.loads(Path(archive_file.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(archive["format"],"eon-native-result-archive")
                    self.assertEqual(archive["schema_version"],2)
                    self.assertEqual(len(archive["payload"]["entries"]),6)
                    self.assertEqual(len(archive["sha256"]),64)
                    # A fresh workbench can inspect history without running or restoring any model.
                    other=browser.new_page(viewport={"width":1440,"height":1000})
                    other_errors=[];other.on("pageerror",lambda e:other_errors.append(str(e)))
                    other.goto(f"http://127.0.0.1:{server.server_port}/multiscale.html")
                    expect(other.locator(".node")).to_have_count(5)
                    other.locator("#run-archive-open").click()
                    other.locator("#run-archive-file").set_input_files(archive_file.value.path())
                    expect(other.locator("#run-cases tr")).to_have_count(6)
                    expect(other.get_by_role("checkbox",name="纳入比较 flow-80",exact=True)).not_to_be_checked()
                    expect(other.locator("#run-archive-status")).to_contain_text("原始文件和计算真实性尚未独立核对")
                    expect(other.locator("#run-report-export")).to_be_disabled()
                    expect(other.locator("#run-cases")).to_contain_text("导入档案")
                    other.locator("#run-compare").click()
                    expect(other.locator("#run-compare-plot polyline")).to_have_count(2)
                    with paced_download(other) as reexport:other.locator("#run-comparison-export").click()
                    reopened=json.loads(Path(reexport.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(reopened["metrics"],comparison["metrics"])
                    self.assertEqual(reopened["cases"],comparison["cases"])
                    self.assertTrue(all(s["source"]=="imported_archive_raw_files_not_reverified" for s in reopened["archive_sources"]))
                    other.locator("#run-multi-panel > summary").click()
                    other.locator("#run-multi-build").click()
                    expect(other.locator("#run-multi-plots svg")).to_have_count(3)
                    expect(other.locator("#run-multi-values")).to_contain_text("导入档案 · 未核原始文件")
                    with paced_download(other) as offline_panels:other.locator("#run-multi-export").click()
                    imported_panels=json.loads(Path(offline_panels.value.path()).read_text(encoding="utf-8"))
                    self.assertTrue(all(s["source"]=="imported_archive_raw_files_not_reverified" for p in imported_panels["panels"] for s in p["archive_sources"]))
                    other.locator("#run-spatial-panel > summary").click()
                    other.locator("#run-spatial-build").click()
                    expect(other.locator("#run-spatial-plot .native-spatial-point")).to_have_count(2)
                    expect(other.locator("#run-spatial-rows")).to_contain_text("导入档案 · 未核原始文件")
                    archive["payload"]["entries"][0]["snapshot"]["rows"][0]["value_si"]+=1
                    other.once("dialog",lambda d:d.accept())
                    other.locator("#run-archive-file").set_input_files({"name":"tampered.json","mimeType":"application/json",
                        "buffer":json.dumps(archive).encode("utf-8")})
                    expect(other.locator("#run-archive-status")).to_contain_text("SHA-256 校验失败")
                    expect(other.locator("#run-cases tr")).to_have_count(6)
                    self.assertFalse(other_errors,other_errors);other.close()
                    training=target(85)
                    page.locator("#study-target-csv").fill(training)
                    page.locator("#study-current-data-id").fill("synthetic-train")
                    page.get_by_role("checkbox",name="inR.R",exact=True).check()
                    page.locator("#study-run").click()
                    expect(page.locator("#study-case-results tr")).to_have_count(2,timeout=300000)
                    link=page.locator('#study-downloads a[download="study_report.json"]')
                    report=page.request.get(link.evaluate("(a)=>a.href")).json()
                    self.assertEqual([c["role"] for c in report["case_reports"]],["train","holdout"])
                    self.assertAlmostEqual(report["final_parameters"][0],.12,delta=.003)
                    for c in report["case_reports"]:
                        self.assertLess(c["objective_final"],.05*c["objective_initial"])
                    self.assertEqual(report["inverse_diagnostics"]["data_rank"],1)
                    self.assertEqual(sum(r["case"]=="held-80" for r in report["native_receipts"]),1)
                    self.assertEqual(report["native_evaluations"],len(report["native_receipts"]))
                    expect(page.locator("#study-fisher tr")).to_have_count(2)
                    expect(page.locator("#study-intervals tr")).to_have_count(1)
                    expect(page.locator("#study-covariance tr")).to_have_count(2)
                    bundle_link=page.locator('#study-downloads a[download="calibrated_cases.json"]')
                    bundle=page.request.get(bundle_link.evaluate("(a)=>a.href")).json()
                    self.assertEqual(len(bundle["cases"]),2)
                    self.assertEqual(len({c["observation_sha256"] for c in report["case_reports"]}),2)
                    for c in bundle["cases"]:
                        self.assertAlmostEqual(next(n for n in c["graph"]["nodes"] if n["id"]=="inR")["params"]["R"],.12,delta=.003)
                    self.assertEqual([next(n for n in c["graph"]["nodes"] if n["id"]=="source")["params"]["P"] for c in bundle["cases"]],[85,80])
                    page.locator("#study-result-channel").select_option("1:0")
                    expect(page.locator("#plot polyline")).to_have_count(3)
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()

if __name__=="__main__":unittest.main()
