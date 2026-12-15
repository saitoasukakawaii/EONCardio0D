"""Local UI, renderer and format regression. Does not run scientific solvers."""
import os
from pathlib import Path
import struct
import tempfile
import threading
import unittest
import zipfile
import xml.etree.ElementTree as ET

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from server import ModelServer, ROOT, plot_bridge


class ResearchTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.server = ModelServer(0, Path(cls.tmp.name) / "not-built")
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=os.environ.get("EON_TEST_BROWSER"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 960})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(5000)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_projection_and_input_guards(self):
        data = {"limits": [0, 2, -1, 1], "series": [[[0, -1], [2, 1], [1, 0]], [[.4, 1]]]}
        self.assertEqual(plot_bridge.render(ROOT, data)["paths"],
                         [[[0, 400], [800, 0], [400, 200]], [[160, 0]]])
        for invalid in ([], [[]], [[[True, 1]]], [[[3, 1]]], [[[0, float("nan")]]],
                        [[[1, 1]]]*33, [[[0, 0]]*40001]):
            with self.assertRaises(ValueError):
                plot_bridge.render(ROOT, dict(data, series=invalid))
        with self.assertRaises(ValueError):
            plot_bridge.render(ROOT, dict(data, path="unsafe"))

    def test_nine_real_downloads(self):
        page = self.page
        page.goto(self.origin + "/transient.html")
        page.evaluate("""async () => {
            const {openFigure} = await import('/research_plot.js');
            await openFigure({title:"压力 · Test",xlabel:"时间 (s)",ylabel:"mmHg",
              series:[{name:"计算",p:[[0,-1],[1,1],[2,0]]},{name:"观测",p:[[.5,.1]],discrete:true}]});
        }""")
        dialog = page.locator(".research-dialog")
        expect(dialog.locator("p")).to_contain_text("Matplot++")
        expect(dialog.locator("svg")).to_be_visible()
        dialog.locator("summary").click()
        dialog.get_by_label("图例 1", exact=True).fill("曲线 <A> & B")
        dialog.get_by_label("图例 1", exact=True).blur()
        dialog.locator("summary").click()
        expect(dialog.locator("svg")).to_contain_text("曲线 <A> & B")
        for ext in ("pdf", "eps", "svg", "emf", "tif", "png", "jpg", "webp", "gif"):
            dialog.locator("select").first.select_option(ext)
            with page.expect_download(timeout=15000) as pending:
                dialog.locator(".research-save").click()
            item = pending.value
            self.assertTrue(item.suggested_filename.endswith("." + ext))
            dest = Path(os.environ.get("EON_FIGURE_TEST_OUTPUT", self.tmp.name)) / ("plot." + ext)
            item.save_as(dest)
            raw = dest.read_bytes()
            if ext == "pdf":
                self.assertTrue(raw.startswith(b"%PDF-"))
                offset = int(raw.split(b"startxref\n")[-1].splitlines()[0])
                self.assertEqual(raw[offset:offset+4], b"xref")
            elif ext == "eps":
                self.assertIn(b"%%BoundingBox: 0 0 1000 592", raw)
            elif ext == "emf":
                self.assertEqual(raw[40:44], b" EMF")
                self.assertEqual(struct.unpack_from("<I", raw, 48)[0], len(raw))
                pos = 0
                for _ in range(struct.unpack_from("<I", raw, 52)[0]):
                    kind, length = struct.unpack_from("<II", raw, pos)
                    self.assertGreaterEqual(length, 8)
                    pos += length
                self.assertEqual((pos, kind), (len(raw), 14))
            elif ext == "svg":
                root = ET.fromstring(raw)
                self.assertIn("压力 · Test", list(root.itertext()))
                self.assertIn("曲线 <A> & B", list(root.itertext()))
                self.assertGreater(len(root.findall("{*}polyline")), 12)
            else:
                with Image.open(dest) as image:
                    image.load()
                    self.assertEqual(image.size, (2000, 1184))
                    self.assertEqual(image.format, {"jpg":"JPEG","tif":"TIFF"}.get(ext, ext.upper()))
                    self.assertLess(image.convert("RGB").getextrema()[0][0], 100)

    def test_draft_validation_cancel_apply_undo_and_tree(self):
        p = self.page
        p.goto(self.origin + "/multiscale.html")
        artery = p.locator('.node[data-node-id="artery"] > b')
        d = p.locator("#vessel-details")
        artery.dblclick()
        expect(d).to_be_visible()
        expect(d.locator(".model-equation")).to_contain_text("∂A")
        d.locator("[name=M]").fill("1")
        expect(d.locator(".research-save")).to_be_disabled()
        d.locator("[name=M]").fill("40")
        expect(d.locator("p")).to_contain_text("2.5000")
        d.get_by_role("button", name="取消", exact=True).click()
        original = p.locator('#params [data-setting="M"]')
        expect(original).to_have_value("20")
        artery.dblclick()
        d.locator("[name=M]").fill("40")
        d.locator(".research-save").click()
        expect(original).to_have_value("40")
        p.locator("#undo").click()
        artery.click()
        expect(original).to_have_value("20")
        p.locator("#preset").select_option("imported_tree")
        p.locator("#example").click()
        p.locator('.node[data-node-id="tree"] > b').dblclick()
        d.locator("select").select_option(index=1)
        d.locator("[name=M]").fill("337")
        d.locator(".research-save").click()
        expect(p.locator('#params [data-tree-param="M"]')).to_have_value("337")

    def test_figure_style_marks_and_zip(self):
        p = self.page
        p.goto(self.origin + "/transient.html")
        p.evaluate("""async () => {
            const {openFigure}=await import('/research_plot.js');
            await openFigure({title:"对照",xlabel:"t",ylabel:"y",series:[
              {name:"采样",p:[[0,1],[1,2]]},{name:"拟合",p:[[0,0],[1,3]]}]});
        }""")
        p.click("#figure-style")
        p.get_by_label("曲线 1 线型").select_option("虚线")
        p.get_by_label("曲线 1 颜色").fill("#ab1234")
        p.get_by_label("曲线 1 颜色").dispatch_event("change")
        p.get_by_label("网格", exact=True).uncheck()
        p.get_by_label("X 刻度位置").fill("0,0.35,0.95")
        p.get_by_label("X 刻度位置").blur()
        expect(p.locator(".research-preview svg")).to_contain_text("0.35")
        p.get_by_label("字体", exact=True).select_option("serif")
        for kind in ["点", "文字", "箭头"]:
            p.get_by_label("标注类型").select_option(kind)
            p.get_by_label("标注文字").fill("图注"+kind)
            p.get_by_role("button", name="添加标注").click()
        p.click("#figure-split")
        p.get_by_label("图片格式").select_option("svg")
        with p.expect_download() as result:
            p.click("#figure-zip")
        with zipfile.ZipFile(result.value.path()) as z:
            self.assertEqual(len(z.namelist()), 2)
            self.assertIsNone(z.testzip())
            svg = z.read(z.namelist()[0]).decode()
            self.assertIn('font-family="serif"', svg)
            self.assertGreater(svg.count("#ab1234"), 20)
            self.assertNotIn("#dbe4eb", svg)
            for kind in ["点", "文字", "箭头"]:
                self.assertIn("图注"+kind, svg)

    def test_tree_table_and_wave_units(self):
        p = self.page
        p.goto(self.origin + "/multiscale.html")
        p.locator("#preset").select_option("imported_tree")
        p.click("#example")
        p.locator('.node[data-node-id="tree"] > b').click()
        p.click("#tree-lab")
        lab = p.locator(".artery-lab")
        lab.get_by_label("distal M", exact=True).fill("48")
        lab.get_by_label("root E", exact=True).fill("900000")
        lab.get_by_label("波形单位").first.select_option("mL/s")
        lab.get_by_label("n1 波形").fill("0,0\n0.004,1")
        with p.expect_download() as result:
            p.click("#tree-save")
        import json
        doc = json.loads(result.value.path().read_text())
        self.assertEqual(doc["waves"][0]["samples"][-1], [.004, 1e-6])
        self.assertEqual(doc["config"]["network"][1]["M"], 48)
        lab.get_by_label("n1 波形").fill("0,0\n0.001,1")
        p.click("#tree-save")
        expect(lab.locator('[role=status]')).to_contain_text("覆盖")
        p.click("#tree-commit")
        p.click("#tree-lab")
        expect(lab.get_by_label("distal M", exact=True)).to_have_value("48")
        expect(lab.get_by_label("root M", exact=True)).to_have_value("20")
        lab.get_by_role("button", name="关闭").click()
        p.click("#undo")
        p.locator('.node[data-node-id="tree"] > b').click()
        p.click("#tree-lab")
        expect(lab.get_by_label("distal M", exact=True)).to_have_value("20")

    def test_separate_run_and_error_channels(self):
        p = self.page
        p.goto(self.origin + "/multiscale.html")
        p.locator("#preset").select_option("imported_tree")
        p.click("#example")
        p.locator(".node.network > b").click()
        p.click("#tree-lab")
        lab = p.locator(".artery-lab")
        lab.get_by_label("n1 波形").fill("0,0\\n0,1")
        p.click("#tree-solve")
        lab.get_by_role("button", name="关闭").click()
        p.click("#open-logs")
        logs = p.locator("#job-logs")
        expect(logs.locator(".jl-lines")).to_contain_text("严格递增")
        expect(logs.locator(".jl-lines")).not_to_contain_text("个外端口")
        with p.expect_download() as result:
            logs.locator('[data-action="save"]').click()
        self.assertTrue(result.value.suggested_filename.startswith("EON-error-"))
        self.assertNotIn("个外端口", result.value.path().read_text())
        logs.locator('[data-view="run"]').click()
        expect(logs.locator(".jl-lines")).to_contain_text("个外端口")
        expect(logs.locator(".jl-lines")).not_to_contain_text("严格递增")
        logs.locator('[data-action="clear"]').click()
        logs.locator('[data-view="error"]').click()
        expect(logs.locator(".jl-lines")).to_contain_text("严格递增")
        logs.locator('[data-action="close"]').click()
        p.evaluate("""async () => {
            const {logJob,logEvent}=await import('/run_logs.js');
            for(let i=0;i<2;i++)logJob('0D', {id:'test',status:'completed',warning:'limit reached'});
            logEvent("source","<img src=x>","error");
        }""")
        p.click("#open-logs")
        expect(logs.locator(".jl-lines img")).to_have_count(0)
        logs.locator('[data-view="run"]').click()
        expect(logs.locator(".jl-warn")).to_have_count(1)

    def test_guides_do_not_submit(self):
        p = self.page
        posts = []
        p.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        for name in ("index", "transient", "phase-inverse-job", "phase-inverse-result",
                     "phase-inverse-run", "inverse-report", "suite", "evidence"):
            with self.subTest(name=name):
                p.goto(self.origin + "/" + name + ".html")
                p.locator("#onboarding-open").click()
                card = p.locator("#onboarding-card")
                for step in range(1, 7):
                    expect(card).to_have_attribute("data-step", str(step))
                    if step == 1:
                        expect(p.locator("#onboarding-spotlight")).to_be_visible()
                    p.locator("#onboarding-next").click()
                expect(card).to_be_hidden()
        self.assertFalse(posts)


if __name__ == "__main__":
    unittest.main(verbosity=2)
