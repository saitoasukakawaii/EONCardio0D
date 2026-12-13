"""Real loopback UI and browser gestures; optional native runner qualification."""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from playwright.sync_api import sync_playwright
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
                    # Drag a new module from the palette, select/edit and delete.
                    page.get_by_role("button",name="1D · TaperedVessel1D",exact=True).drag_to(page.locator("#stage"),target_position={"x":280,"y":240})
                    page.wait_for_function("document.querySelectorAll('.node').length===6")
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
                    page.wait_for_function("document.querySelectorAll('.node').length===5")
                    if os.environ.get("EON_MULTISCALE_EXE"):
                        self.assertTrue(page.locator("#run").is_enabled())
                        page.locator("#run").click()
                        page.wait_for_selector('#links a[href$="fields.csv"]',timeout=180000)
                        page.wait_for_function("document.querySelector('#plot polyline')!==null",timeout=15000)
                        self.assertIn("completed",page.locator("#status").inner_text())
                        page.locator("#mode").select_option("profile")
                        page.locator("#frame").press("ArrowRight")
                        self.assertGreater(page.locator("#plot polyline").count(),0)
                    else:self.assertTrue(page.locator("#run").is_disabled())
                    self.assertFalse(errors,errors);browser.close()
            finally:server.shutdown();worker.join()
if __name__=="__main__":unittest.main()
