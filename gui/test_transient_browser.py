"""Chromium test of the actual native transient GUI, no periodic long replay."""
import csv
import io
import json
import math
import os
from threading import Thread
import unittest
from playwright.sync_api import sync_playwright, expect
import server as bridge

class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=bridge.ModelServer(0,bridge.DEFAULT_EON,os.environ["EON_TRANSIENT_EXE"],os.environ["EON_TRANSIENT_PROFILE"])
        cls.thread=Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch()
        cls.url=f"http://127.0.0.1:{cls.server.server_port}/"
    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop();cls.server.shutdown();cls.thread.join();cls.server.server_close()
    def test_editor_to_transient_and_native_runs(self):
        page=self.browser.new_page(viewport={"width":1440,"height":900},accept_downloads=True)
        self.addCleanup(page.close);errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(20000);page.goto(self.url)
        page.wait_for_selector('[data-example="mixed"]',state="attached")
        page.click("#examples");page.click('[data-example="mixed"]')
        expect(page.locator("#title")).to_contain_text("混合血管闭环",timeout=20000)
        page.click("#transient");page.wait_for_url("**/transient.html")
        expect(page.locator("#availability")).to_contain_text("就绪",timeout=20000)
        expect(page.locator("#run")).to_be_enabled(timeout=20000)
        model=json.loads(page.input_value("#network"))
        expected=bridge.parse_model(bridge.EXAMPLES["mixed"].read_text(encoding="utf-8"))
        self.assertEqual(model,expected)
        # A short RC analytic network exercises the actual UI launch; the
        # imported mixed snapshot is not modified in the original editor.
        rc={"hr":60,"modules":[{"type":"Pressure","name":"S","P":10},
            {"type":"C","name":"A","C":2,"Vinit":1},{"type":"R","name":"feed","from":"S","to":"A","R":3}]}
        page.fill("#network",json.dumps(rc));page.fill("#duration","0.25")
        page.fill("#relative","0.000001");page.click("#run")
        page.wait_for_selector("#output",state="visible",timeout=100000)
        self.assertIn("瞬态完成",page.inner_text("#metrics"))
        page.select_option("#signal","V_A")
        self.assertGreater(page.locator("#plot polyline").count(),0)
        with page.expect_download() as d:page.click("#wave")
        rows=list(csv.DictReader(io.StringIO(d.value.path().read_text(encoding="utf-8"))))
        self.assertEqual(len(rows),33);self.assertEqual(float(rows[0]["time_s"]),0)
        self.assertEqual(float(rows[-1]["time_s"]),.25)
        # Changing the selected model must invalidate the old result.
        expect(page.locator('#backend option[value="cvsim21_events"]')).to_be_enabled(timeout=20000)
        page.select_option("#backend","cvsim21_events")
        self.assertTrue(page.is_hidden("#output"))
        page.fill("#duration","1");page.click("#run")
        page.wait_for_selector("#output",state="visible",timeout=100000)
        self.assertIn("ventricles",page.inner_text("#event-rows"))
        page.select_option("#signal","HR_signal")
        expect(page.locator("#plot")).to_contain_text("bpm")
        with page.expect_download() as d:page.click("#events")
        self.assertIn("ventricles",d.value.path().read_text(encoding="utf-8"))
        page.select_option("#backend","bound_feedback_be")
        self.assertTrue(page.is_hidden("#output"))
        self.assertTrue(page.is_hidden("#relative-row"))
        page.click("#load-bound-example")
        self.assertEqual(page.locator("#bindings fieldset").count(),2)
        page.click("#add-binding");self.assertEqual(page.locator("#bindings fieldset").count(),3)
        page.locator("#bindings fieldset").last.get_by_role("button",name="删除绑定").click()
        self.assertEqual(page.locator("#bindings fieldset").count(),2)
        with page.expect_download() as d:page.click("#export")
        exported=json.loads(d.value.path().read_text(encoding="utf-8"))
        self.assertEqual(exported["backend"],"bound_feedback_be")
        self.assertEqual(exported["model"]["bindings"][1]["target"],"A")
        page.click("#run");page.wait_for_selector("#output",state="visible",timeout=100000)
        page.select_option("#signal","feedback_v_applied")
        expect(page.locator("#plot")).to_contain_text("mL")
        self.assertIn("phase_reset",page.inner_text("#event-rows"))
        page.select_option("#backend","bound_feedback_trapezoid")
        self.assertTrue(page.is_hidden("#output"))
        expect(page.locator("#bound-adaptive")).to_be_visible()
        expect(page.locator("#relative-row")).to_be_visible()
        page.fill("#relative","0.000001")
        page.fill("#bound-min-dt","0.0000001")
        page.fill("#bound-absolute","0.0000001")
        with page.expect_download() as d:page.click("#export")
        adaptive=json.loads(d.value.path().read_text(encoding="utf-8"))
        self.assertEqual(adaptive["backend"],"bound_feedback_trapezoid")
        self.assertEqual(adaptive["controls"]["min_dt"],1e-7)
        self.assertEqual(adaptive["model"]["bindings"],exported["model"]["bindings"])
        page.click("#run");page.wait_for_selector("#output",state="visible",timeout=100000)
        page.select_option("#signal","feedback_v_applied")
        expect(page.locator("#plot")).to_contain_text("mL")
        page.select_option("#backend","hybrid_feedback_be")
        expect(page.locator("#hybrid-feedback-note")).to_be_visible()
        page.click("#run")
        expect(page.locator("#message")).to_contain_text("仅支持阻力倍率")
        self.assertTrue(page.is_hidden("#output"))
        page.locator("#bindings fieldset").last.get_by_role("button",name="删除绑定").click()
        with page.expect_download() as d:page.click("#export")
        hybrid=json.loads(d.value.path().read_text(encoding="utf-8"))
        self.assertEqual(hybrid["backend"],"hybrid_feedback_be")
        self.assertEqual(len(hybrid["model"]["bindings"]),1)
        page.click("#run");page.wait_for_selector("#output",state="visible",timeout=100000)
        page.select_option("#signal","feedback_r_applied")
        expect(page.locator("#plot")).to_contain_text("1")
        page.locator('#bindings [data-field="gain"]').first.fill("0.06")
        self.assertTrue(page.is_hidden("#output"))
        page.locator('header a').click();page.wait_for_url(self.url)
        # The editor restores its original model title, not the transient
        # menu's localized display alias. Verify the actual graph export.
        expect(page.locator("#title")).to_have_text(expected["title"],timeout=20000)
        with page.expect_download() as d:page.click("#save")
        self.assertEqual(bridge.parse_model(d.value.path().read_text(encoding="utf-8")),expected)
        self.assertEqual(errors,[])
    def test_canvas_feedback_drag_and_handoff(self):
        page=self.browser.new_page(viewport={"width":1440,"height":900},accept_downloads=True)
        self.addCleanup(page.close);errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(20000);page.goto(self.url)
        page.wait_for_selector('[data-example="mixed"]',state="attached")
        model={"title":"Feedback canvas fixture","hr":60,"modules":[
            {"type":"Pressure","name":"S","P":80},
            {"type":"R","name":"feed","R":3,"from":"S","to":"A"},
            {"type":"C","name":"A","C":2,"Vinit":10,"V0":5}]}
        page.locator("#file").set_input_files({"name":"fixture.json","mimeType":"application/json",
            "buffer":json.dumps(model).encode()})
        expect(page.locator("#title")).to_have_text(model["title"])
        palette=page.locator('[data-type="Feedback"]')
        palette.scroll_into_view_if_needed()
        stage=page.locator("#canvas").bounding_box()
        palette.drag_to(page.locator("#canvas"),target_position={"x":int(stage["width"]*.5),"y":int(stage["height"]*.8)})
        expect(page.locator("#canvas .drawflow-node.feedback")).to_have_count(1)
        controller=page.locator("#canvas .drawflow-node.feedback")
        cid=controller.get_attribute("id")
        page.locator("#fit").click()
        def drag(a,b):
            x=a.bounding_box();y=b.bounding_box()
            self.assertIsNotNone(x);self.assertIsNotNone(y)
            page.mouse.move(x["x"]+x["width"]/2,x["y"]+x["height"]/2)
            page.mouse.down()
            page.mouse.move(y["x"]+y["width"]/2,y["y"]+y["height"]/2,steps=12)
            page.mouse.up()
        pressure=page.locator('#node-1 .ctrl-pressure')
        measure=page.locator('#'+cid+' .ctrl-measure')
        drag(pressure,measure)
        expect(page.locator(".control-overlay .control-arrow")).to_have_count(1)
        page.locator('#'+cid+' .ctrl-command').click()
        page.locator('#node-2 .ctrl-effector').click()
        expect(page.locator(".control-overlay .control-arrow")).to_have_count(2)
        expect(page.locator("#status")).to_contain_text("模型检查通过")
        self.assertEqual(page.locator("#canvas .connection").count(),2)
        controller.locator(".tile").click()
        for key,value in {"filter_tau":".1","gain":".05","tau":".5","delay":".25","upper":"3"}.items():
            field=page.locator('#fields [name="'+key+'"]')
            field.fill(value);field.press("Tab")
        # Reference follows the physical branch's stable ID after a rename.
        page.locator("#node-2 .tile").click()
        field=page.locator('#fields [name="name"]')
        field.fill("feed_renamed");field.press("Tab")
        expect(page.locator("#node-2 .tile")).to_contain_text("feed_renamed")
        expect(page.locator(".control-overlay .control-arrow")).to_have_count(2)
        page.click("#delete")
        expect(page.locator(".control-overlay .control-arrow")).to_have_count(1)
        page.click("#undo")
        expect(page.locator(".control-overlay .control-arrow")).to_have_count(2)
        page.click("#more")
        with page.expect_download() as d:page.click("#project")
        saved=d.value.path().read_bytes()
        draft=json.loads(saved)["graph"]
        self.assertEqual(len(draft["nodes"]),3);self.assertEqual(len(draft["edges"]),2)
        self.assertEqual(len(draft["feedback"]),1)
        self.assertEqual(draft["feedback"][0]["targetId"],2)
        page.locator("#file").set_input_files({"name":"fixture.eon","mimeType":"application/json","buffer":saved})
        expect(page.locator(".control-overlay .control-arrow")).to_have_count(2)
        page.click("#save")
        expect(page.locator("#toast")).to_contain_text("周期 YAML 不支持反馈")
        page.click("#run");page.wait_for_url("**/transient.html")
        expect(page.locator("#backend")).to_have_value("bound_feedback_be")
        self.assertEqual(page.locator("#bindings fieldset").count(),1)
        self.assertEqual(page.locator('#bindings [data-field="target"]').input_value(),"feed_renamed")
        self.assertEqual(page.locator('#bindings [data-field="sensor"]').input_value(),"S")
        page.fill("#duration","2");page.fill("#sample","8")
        page.fill("#bound-dt",".125");page.fill("#bound-max-dt",".01")
        expect(page.locator("#run")).to_be_enabled(timeout=20000)
        page.click("#run");page.wait_for_selector("#output",state="visible",timeout=100000)
        with page.expect_download() as d:page.click("#wave")
        rows=list(csv.DictReader(io.StringIO(d.value.path().read_text(encoding="utf-8"))))
        self.assertEqual(len(rows),17)
        for row in rows:
            t=float(row["time_s"])
            self.assertAlmostEqual(float(row["feedback_feedback_1_applied"]),2-math.exp(-max(0,t-.375)/.5),places=11)
            self.assertAlmostEqual(float(row["V_A"])-10,float(row["I_feed_renamed"]),places=7)
        self.assertEqual(errors,[])
if __name__=="__main__":unittest.main()
