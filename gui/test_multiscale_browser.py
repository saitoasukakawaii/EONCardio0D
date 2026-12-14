"""Real loopback UI and browser gestures; optional native runner qualification."""
import csv
import io
import json
import os
import time
from pathlib import Path
import tempfile
import threading
import unittest
from playwright.sync_api import sync_playwright, expect
from server import ModelServer

class MixedBrowser(unittest.TestCase):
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
                    with page.expect_download() as dl:page.locator("#save").click()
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
                        with page.expect_download() as manifest:page.locator("#manifest").click()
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
                        with page.expect_download() as audit_download:page.locator("#coupling-audit-export").click()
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
                        page.locator("#study-workbench summary").click()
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
                            self.assertGreaterEqual(page.locator("#plot polyline").count(),3)
                            graph_link=page.locator('#study-downloads a[download="calibrated_graph.json"]')
                            candidate=page.request.get(graph_link.evaluate("(a)=>a.href")).json()
                            self.assertAlmostEqual(next(n for n in candidate["nodes"] if n["id"]=="inR")["params"]["R"],.12,delta=.003)
                            expect(page.locator("#study-apply")).to_be_enabled()
                            page.once("dialog",lambda dialog:dialog.accept())
                            page.locator("#study-apply").click()
                            expect(page.locator("#study-workbench")).to_be_hidden()
                    else:self.assertTrue(page.locator("#run").is_disabled())
                    # Real YAML import exposes actual terminal node IDs and retains graph.
                    page.locator("#new").click()
                    page.locator("#network-file").set_input_files({
                        "name":"tree.yaml","mimeType":"application/yaml",
                        "buffer":b"blood: {rho: 1060, mu: 0.004, sigma: 0.5}\nsolver: {Period: 0.8, Ccfl: 0.5}\nnetwork:\n  - {label: root, sn: 1, tn: 2, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, inlet: external}\n  - {label: distal, sn: 2, tn: 3, L: 0.1, M: 20, R0: 0.003, E: 700000, h0: 0.0003, Pd: 10000, outletType: external}\n"})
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
                        page.locator("#reference-workbench summary").click()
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
                        page.locator("#reference-compare").click()
                        expect(page.locator("#reference-metrics")).to_contain_text("RMSE 0.0000")
                        expect(page.locator("#reference-status")).to_contain_text("未收敛")
                        expect(page.locator("#plot polyline")).to_have_count(2)
                        with page.expect_download() as report_download:page.locator("#reference-export").click()
                        report=json.loads(Path(report_download.value.path()).read_text(encoding="utf-8"))
                        self.assertFalse(report["converged"])
                        self.assertEqual(report["rmse"],0)
                        self.assertEqual(report["matched_samples"],report["reference_samples"])
                        page.locator("#reference-offset").fill("10")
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
                        with page.expect_download() as wave_report:page.locator("#wave-export").click()
                        wave=json.loads(Path(wave_report.value.path()).read_text(encoding="utf-8"))
                        self.assertEqual(wave["mode"],"periodic")
                        self.assertFalse(wave["converged"])
                        self.assertGreaterEqual(len(wave["samples"]),3)
                        page.locator("#new").click()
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
                        expect(page.locator("#flow-overlay")).to_be_visible()
                        page.locator("#flow-overlay summary").click()
                        expect(page.locator("#flow-overlay-table tr")).to_have_count(2)
                        page.locator("#flow-overlay-enable").check()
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
                        with page.expect_download() as report:page.locator("#probe-export").click()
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
                        with page.expect_download() as wave_report:page.locator("#wave-export").click()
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
                    with page.expect_download() as plain:page.locator("#save").click()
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
                    with page.expect_download() as saved:page.locator("#save-workspace").click()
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
                    with page.expect_download() as plain_folded:page.locator("#save").click()
                    self.assertEqual(json.loads(Path(plain_folded.value.path()).read_text(encoding="utf-8")),original)
                    with page.expect_download() as folded:page.locator("#save-workspace").click()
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
                    with page.expect_download() as exported:page.locator("#save").click()
                    doc=json.loads(Path(exported.value.path()).read_text(encoding="utf-8"))
                    self.assertEqual(doc["settings"]["coupling"]["linear_solver"],"sparse_gmres")
                    self.assertEqual(doc["settings"]["coupling"]["max_iterations"],32)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                        with page.expect_download() as manifest:page.locator("#manifest").click()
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
                    with page.expect_download() as legacy:page.locator("#save").click()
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
                        with page.expect_download() as before_download:page.locator("#manifest").click()
                        before=json.loads(Path(before_download.value.path()).read_text(encoding="utf-8"))
                    page.locator("#tree-expand").click()
                    expect(page.locator(".node.network")).to_have_count(0,timeout=20000)
                    expect(page.locator(".node")).to_have_count(6)
                    expect(page.locator(".edge")).to_have_count(5)
                    if os.environ.get("EON_MULTISCALE_COMPILER"):
                        expect(page.locator("#status")).to_contain_text("原生 manifest 完全一致")
                        page.locator("#check").click()
                        expect(page.locator("#status")).to_contain_text("拓扑编译通过")
                        with page.expect_download() as after_download:page.locator("#manifest").click()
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
                    page.locator("#run").click()
                    expect(page.locator("#study-workbench")).to_be_visible(timeout=180000)
                    page.locator("#study-workbench summary").click()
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
                        page.locator("#run").click()
                        expect(page.locator("#study-workbench")).to_be_visible(timeout=180000)
                        expect(page.locator("#run")).to_be_enabled()
                        if page.locator("#study-workbench").get_attribute("open") is None:
                            page.locator("#study-workbench summary").click()
                        page.locator("#study-mode").select_option("inverse")
                        option=page.locator("#study-channels option").filter(has_text="artery · pressure_pa · cell 0 [域").first
                        page.locator("#study-channels").select_option(value=option.get_attribute("value"))
                    baseline(80)
                    held=target(80)
                    page.locator("#study-target-csv").fill(held)
                    page.locator("#study-current-data-id").fill("synthetic-held")
                    page.locator("#study-case-name").fill("held-80")
                    page.locator("#study-case-role").select_option("holdout")
                    page.locator("#study-capture").click()
                    expect(page.locator("#study-cases tr")).to_have_count(1)
                    baseline(85)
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
