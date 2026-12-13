"""Chromium test of the actual native transient GUI, no periodic long replay."""
import csv
import io
import json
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
        page.locator('#bindings [data-field="gain"]').first.fill("0.06")
        self.assertTrue(page.is_hidden("#output"))
        page.locator('header a').click();page.wait_for_url(self.url)
        # The editor restores its original model title, not the transient
        # menu's localized display alias. Verify the actual graph export.
        expect(page.locator("#title")).to_have_text(expected["title"],timeout=20000)
        with page.expect_download() as d:page.click("#save")
        self.assertEqual(bridge.parse_model(d.value.path().read_text(encoding="utf-8")),expected)
        self.assertEqual(errors,[])
if __name__=="__main__":unittest.main()
