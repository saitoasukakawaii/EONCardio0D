"""Optional Chromium interaction test. Requires Playwright, PyYAML and a native build."""
import csv
import io
import json
import os
import re
from pathlib import Path
from threading import Thread
from tempfile import TemporaryDirectory
import unittest

from playwright.sync_api import sync_playwright

if __package__:
    from .server import DEFAULT_EON, EXAMPLES, ModelServer, parse_model
else:
    from server import DEFAULT_EON, EXAMPLES, ModelServer, parse_model


class EditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A packaging test can supply the URL of the running GUI executable.
        cls.url = os.environ.get("EON_GUI_URL")
        if cls.url:
            if not re.fullmatch(r"http://127[.]0[.]0[.]1:[0-9]+/", cls.url):
                raise ValueError("EON_GUI_URL must point to the local test server")
        else:
            exe = os.environ.get("EON_EXE", DEFAULT_EON)
            server = ModelServer(0, exe)
            cls.addClassCleanup(server.server_close)
            if not server.available:
                raise RuntimeError("Build eon-cardio0d or set EON_EXE before running browser tests")
            Thread(target=server.serve_forever, daemon=True).start()
            cls.addClassCleanup(server.shutdown)
            cls.url = f"http://127.0.0.1:{server.server_port}/"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=os.environ.get('EON_CHROMIUM'))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.errors = []
        self.page = self.browser.new_page(viewport={"width":1440, "height":900})
        self.addCleanup(self.page.close)
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.set_default_timeout(8000)
        self.page.goto(self.url)
        self.page.wait_for_selector("#node-2")
        self.assertEqual(self.counts(), (14,14))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def counts(self):
        p = self.page
        return (p.locator(".drawflow-node").count(), p.locator(".connection .arrow").count())

    def download(self, selector):
        with self.page.expect_download() as event:
            self.page.click(selector)
        return event.value.path().read_text(encoding="utf-8")

    def test_display_name(self):
        p = self.page
        original = self.download("#save")
        p.locator(".drawflow-node").filter(has_text="肺静脉").first.click()
        p.fill("#display-name", "肺静脉 <左>")
        p.locator("#display-name").blur()
        self.assertIn("肺静脉 <左>", p.inner_text(".in-heading-row"))
        self.assertEqual(self.download("#save"), original)
        self.assertEqual(p.locator(".tile strong", has_text="肺静脉 <左>").count(), 1)
        p.click("#undo")
        self.assertEqual(p.locator(".tile strong", has_text="肺静脉 <左>").count(), 0)

    def test_channels(self):
        p = self.page
        self.assertEqual(p.locator('.period-pin').count(),4)
        self.assertEqual(p.locator('.connection.mechanical').count(),0)
        self.assertTrue(p.is_disabled('#show-mechanical'))
        self.assertTrue(p.is_hidden('.period-overlay'))
        self.assertEqual(self.counts(),(14,14))
        p.click('#show-period')
        self.assertTrue(p.is_visible('.period-overlay'))
        p.click('#show-period')
        self.assertTrue(p.is_hidden('.period-overlay'))
        p.click('#examples')
        p.click('[data-example="ks_full"]')
        p.wait_for_selector('#node-15')
        expected = parse_model(EXAMPLES['ks_full'].read_text(encoding='utf-8'))
        self.assertEqual(p.locator('.connection.mechanical.output_2').count(),4)
        self.assertEqual(p.locator('.connection.output_1').count(),14)
        self.assertEqual(p.locator('.period-pin').count(),4)
        self.assertEqual(p.locator('.coupling-slot').all_text_contents(),['房','室','房','室'])
        self.assertIn('2 对',p.inner_text('#show-mechanical'))
        p.click('#node-15')
        self.assertEqual(p.locator('.in-pair b').all_text_contents(),['LA','LV'])
        p.click('#show-mechanical')
        self.assertTrue(p.is_hidden('#node-1 .output_2'))
        self.assertTrue(p.is_hidden('#node-15 .input_1'))
        self.assertEqual(p.locator('.mechanical:visible').count(),0)
        self.assertEqual(parse_model(self.download('#save')),expected)
        p.click('#show-mechanical')
        path = p.locator('.node_out_node-1.node_in_node-15 .main-path')
        point = path.evaluate("""e => {
            const p = e.getPointAtLength(e.getTotalLength()/2);
            const m = new DOMPoint(p.x,p.y).matrixTransform(e.getScreenCTM());
            return [m.x,m.y];
        }""")
        p.mouse.click(*point)
        self.assertIn('LA ⇄ Left',p.inner_text('#fields'))
        p.keyboard.press('Delete')
        self.assertEqual(self.counts(),(16,17))
        self.assertTrue(p.is_visible('#status.warning'))
        p.keyboard.press('Control+z')
        self.assertEqual(self.counts(),(16,18))
        p.click('#redo')
        self.assertEqual(self.counts(),(16,17))
        p.drag_and_drop('#node-1 .output_1','#node-15 .input_1')
        self.assertIn('菱形',p.inner_text('#toast'))
        self.assertEqual(self.counts(),(16,17))
        p.drag_and_drop('#node-1 .output_2','#node-6 .input_1')
        self.assertIn('力学',p.inner_text('#toast'))
        self.assertEqual(self.counts(),(16,17))
        p.drag_and_drop('#node-1 .output_2','#node-15 .input_1')
        self.assertEqual(self.counts(),(16,18))
        self.assertFalse(p.is_visible('#status.warning'))
        self.assertEqual(parse_model(self.download('#save')),expected)
        p.reload()
        p.wait_for_selector('#node-15')
        self.assertEqual(p.locator('.connection.mechanical').count(),4)
        self.assertEqual(parse_model(self.download('#save')),expected)

    def test_mynard_coronary_import(self):
        p = self.page
        case = Path(__file__).resolve().parents[1]/"validation"/"mynard"/"coronary.yaml"
        expected = parse_model(case.read_text(encoding="utf-8"))
        p.set_input_files('#file',case)
        p.wait_for_selector('#node-20')
        self.assertEqual(parse_model(self.download('#save')),expected)
        p.click('#run')
        p.wait_for_selector('.res-trace',state='attached',timeout=90000)
        for channel in ('P_Endo.a','V_Epi.v','Q_Mid.mid'):
            p.select_option('[aria-label="主变量"]',channel)
            self.assertEqual(p.input_value('[aria-label="主变量"]'),channel)

    def test_leaflet_limits(self):
        p = self.page
        root = Path(__file__).resolve().parents[1]
        case = root/"validation/replay/ks2006b/aortic_regurgitation.yaml"
        cfg = parse_model(case.read_text(encoding="utf-8"))
        p.set_input_files("#file", case)
        p.wait_for_function("t => document.querySelector('#examples').title === t", arg=cfg["title"])
        self.assertEqual(parse_model(self.download("#save")), cfg)
        p.click("#node-5")
        field = p.locator('input[name="min_deg"]')
        self.assertEqual(float(field.input_value()), 25)
        field.fill("5")
        field.press("Enter")
        revised = parse_model(self.download("#save"))
        self.assertEqual(revised["modules"][4]["min_deg"], 5)

    def test_pressure_law_and_flow_source(self):
        p=self.page
        root=Path(__file__).resolve().parents[1]
        for case in [root/"validation/replay/arteries/native/source_nominal.yaml",
                     root/"examples/verified/vascular/R_RCR.yaml"]:
            with self.subTest(filename=case.name):
                p.set_input_files('#file',case)
                cfg=parse_model(case.read_text(encoding='utf-8'))
                p.wait_for_function("t => document.querySelector('#examples').title === t",arg=cfg['title'])
                self.assertEqual(parse_model(self.download('#save')),cfg)
                with p.expect_response('**/api/run',timeout=95000) as reply:
                    p.click('#run')
                result=reply.value.json()
                self.assertIn('summary',result,str(result)[:220])
                s=result["summary"]
                self.assertTrue(s["converged"])
                self.assertLess(s["volume_max_drift_ml"],1.e-6)
                if case.stem=='source_nominal':
                    self.assertAlmostEqual(s["P_AO_mean_mmHg"],86.24,delta=1.)
                p.wait_for_selector(".res-trace",state="attached")

    def test_aortic_closure(self):
        p = self.page
        for stem, event in [("sharma",.3399),("sharma_sinus_fit",.342),("joint_sharma",.343175)]:
            cfg=parse_model(EXAMPLES[stem].read_text(encoding="utf-8"))
            steps=cfg["steps_per_cycle"]
            size=round(.13*steps)+1
            if stem!="sharma":
                p.click("#examples")
                p.click(f'[data-example="{stem}"]')
                p.wait_for_function("t => document.querySelector('#examples').title === t",arg=cfg["title"])
            with p.expect_response("**/api/run",timeout=95000) as reply:
                p.click("#run")
            payload=reply.value.json()
            self.assertTrue(payload.get("closure"),str(payload)[:180])
            local=payload["closure"]
            self.assertAlmostEqual(local["time"],event,delta=.0001)
            self.assertEqual(len(local["series"]["phase_s"]),size)
            self.assertEqual(len(local["paper"]),10)
            p.get_by_role("button",name="关瓣放大").click()
            p.wait_for_selector(".res-seat",state="attached")
            self.assertEqual(p.locator(".res-paper").count(),10)
            self.assertEqual(p.locator(".res-trace").count(),2)
            data=list(csv.DictReader(io.StringIO(self.download(".res-download"))))
            self.assertEqual(len(data),steps)
            first=round(local["series"]["phase_s"][0]*steps)-1
            for key,values in local["series"].items():
                self.assertEqual(values,[float(r[key]) for r in data[first:first+size]])
            p.locator(".res-plot").press("ArrowRight")
            self.assertIn("P_AO",p.inner_text(".res-tip"))
            p.click(".res-mode:first-child")
            self.assertEqual(p.locator(".res-paper").count(),0)
            self.assertEqual(p.locator(".res-trace").count(),2)

    def test_verified_examples(self):
        p = self.page
        for name, sv, output in [("regazzoni",72.666382,6.321977),("shi_hose_2009",84.448910,5.066935),
                                 ("cvsim6",84.719009,5.930331)]:
            with self.subTest(name=name):
                p.click('#examples')
                p.click(f'[data-example="{name}"]')
                cfg = parse_model(EXAMPLES[name].read_text(encoding="utf-8"))
                p.wait_for_function("t => document.querySelector('#examples').title === t",arg=cfg['title'])
                self.assertEqual(parse_model(self.download('#save')), cfg)
                with p.expect_response('**/api/run',timeout=95000) as reply:
                    p.click('#run')
                result = reply.value.json()
                self.assertIn('summary', result, str(result)[:360])
                s = result['summary']
                self.assertTrue(s['converged'])
                self.assertLess(s['volume_max_drift_ml'],1e-7)
                self.assertAlmostEqual(s['AV_ml_per_beat'],sv,delta=.002)
                self.assertAlmostEqual(s['CO_L_min'],output,delta=.0002)
                p.wait_for_selector('.res-ok')
                self.assertEqual(p.locator('.res-trace').count(),2)
                if name=="cvsim6":
                    label=p.locator(".res-plot svg").get_attribute("aria-label")
                    self.assertIn("P_LV",label)
                    self.assertIn("P_SA",label)

    def test_mynard_heart(self):
        p = self.page
        p.click('#examples')
        p.click('[data-example="mynard"]')
        p.wait_for_selector('.coupling-slot')
        expected = parse_model(EXAMPLES['mynard'].read_text(encoding='utf-8'))
        self.assertEqual(p.locator('.coupling-slot').all_text_contents(),['LA','LV','RA','RV'])
        self.assertEqual(p.locator('.connection.mechanical').count(),4)
        self.assertEqual(p.locator('.period-pin').count(),4)
        self.assertIn('1 组',p.inner_text('#show-mechanical'))
        self.assertEqual(p.input_value('[name="activation"]'),'mynard')
        self.assertIn('自由壁',p.inner_text('.in-legend'))
        p.locator('.drawflow-node').filter(has_text='四腔耦合').click()
        self.assertEqual(p.locator('.in-pair b').all_text_contents(),['LA','LV','RA','RV'])
        screenshot = os.environ.get("EON_SCREENSHOT")
        if screenshot:
            # Include the entire 0D loop and the live four-port inspector.
            p.set_viewport_size({"width":1820, "height":1120})
            p.click('#fit')
            p.mouse.move(0,0)
            p.evaluate("document.fonts.ready.then(() => true)")
            p.screenshot(path=screenshot, animations="disabled", caret="hide")
        p.click('#show-mechanical')
        self.assertEqual(p.locator('.mechanical:visible').count(),0)
        self.assertEqual(parse_model(self.download('#save')),expected)
        p.click('#run')
        p.wait_for_selector('.res-trace',state='attached',timeout=90000)
        for channel in ('Ppc_Heart','Zeta_MV'):
            p.select_option('[aria-label="主变量"]',channel)
            self.assertEqual(p.input_value('[aria-label="主变量"]'),channel)

    def test_pressure_boundary(self):
        p = self.page
        p.click('#new')
        for kind,x in [('Pressure',180),('R',440),('C',700)]:
            p.drag_and_drop(f'[data-type="{kind}"]','#canvas',target_position={'x':x,'y':240})
        p.click('#node-1')
        p.fill('[name="P"]','92.5')
        p.press('[name="P"]','Enter')
        for i in (1,2):
            p.drag_and_drop(f'#node-{i} .output_1',f'#node-{i+1} .input_1')
        self.assertEqual(self.counts(),(3,2))
        self.assertEqual(p.locator('.period-pin,.connection.mechanical').count(),0)
        cfg = parse_model(self.download('#save'))
        self.assertEqual(cfg['modules'][0],dict(type='Pressure',name='Pressure1',P=92.5))
        p.click('#run')
        # A constant pressure trace has a zero-height SVG bounding box.
        p.wait_for_selector('.res-trace',state='attached')
        self.assertEqual(p.locator('option[value="V_Pressure1"]').count(),0)
        table = list(csv.DictReader(io.StringIO(self.download('.res-download'))))
        self.assertEqual(len(table),cfg['steps_per_cycle'])
        self.assertTrue(all(float(row['P_Pressure1'])==92.5 for row in table))
        self.assertAlmostEqual(float(table[-1]['P_C1']),92.5,delta=.01)
        self.assertIn('最大平衡误差',p.inner_text('.res-metrics'))

    def test_pulmonary_waveforms(self):
        p = self.page
        p.click('#examples')
        p.click('[data-example="ph20"]')
        p.wait_for_selector('#node-3.selected')
        self.assertEqual(self.counts(),(8,7))
        self.assertEqual(p.locator('.period-pin').count(),0)
        p.click('#run')
        p.wait_for_selector('.res-ok',timeout=30000)
        self.assertEqual(p.input_value('[aria-label="主变量"]'),'P_RV')
        self.assertEqual(p.input_value('[aria-label="同单位对照变量"]'),'P_PA')
        self.assertEqual(p.locator('.res-trace').count(),2)
        self.assertEqual(p.locator('option[value="V_RA"],option[value="V_LA"]').count(),0)

    def test_drag_wire_and_simulate(self):
        p = self.page
        p.click("#new")
        for kind,x,y in [('Chamber',220,180),('Valve',520,180),('C',520,460),('R',220,460)]:
            p.drag_and_drop(f'[data-type="{kind}"]','#canvas',target_position={'x':x,'y':y})
        self.assertEqual(self.counts(),(4,0))
        p.drag_and_drop('#node-1 .output','#node-3 .input')
        self.assertEqual(self.counts(),(4,0))
        p.click("#run")
        self.assertTrue(p.is_visible("#warnings"))
        p.click("#status")
        for source,target in [(1,2),(2,3),(3,4),(4,1)]:
            p.drag_and_drop(f"#node-{source} .output",f"#node-{target} .input")
        self.assertEqual(self.counts(),(4,4))
        self.assertFalse(p.is_visible("#status.warning"))
        p.click("#node-1")
        p.fill('[name="Ea"]','1.5')
        p.press('[name="Ea"]','Enter')
        cfg = parse_model(self.download("#save"))
        self.assertEqual(cfg['modules'][0]['Ea'],1.5)
        self.assertEqual(cfg['modules'][1]['from'],'Chamber1')
        self.assertEqual(cfg['modules'][1]['to'],'C1')
        p.click("#run")
        p.wait_for_selector(".res-trace")
        p.click(".res-mode:nth-child(2)")
        self.assertEqual(p.locator(".res-trace").count(),1)
        self.assertEqual(p.locator(".res-mode:nth-child(2)").get_attribute('aria-pressed'),'true')
        table = list(csv.reader(io.StringIO(self.download(".res-download"))))
        self.assertEqual(len(table),801)
        self.assertIn('P_Chamber1',table[0])
        p.click("#collapse")
        p.click("#node-2")
        p.fill('[name="R"]','0.01')
        p.press('[name="R"]','Enter')
        self.assertEqual(p.locator('.res-trace').count(),0)

    def test_heart_history_and_draft(self):
        p = self.page
        p.click('#new')
        p.drag_and_drop('[data-type="Heart"]','#canvas',target_position={'x':430,'y':310})
        self.assertEqual(self.counts(),(8,6))
        self.assertEqual(p.locator('.period-pin').count(),4)
        self.assertEqual(p.locator('.connection.mechanical').count(),0)
        pos = p.locator('#node-1').bounding_box()
        x,y = pos['x']+42,pos['y']+29
        p.mouse.move(x,y)
        p.mouse.down()
        p.mouse.move(x+32,y-82,steps=8)
        p.mouse.up()
        self.assertLess(p.locator('#node-1').bounding_box()['y'],y-90)
        p.click('#more')
        text = self.download('#project')
        draft = json.loads(text)['graph']
        self.assertLess(draft['nodes'][0]['y'],draft['nodes'][1]['y'])
        self.assertEqual(draft['nodes'][2]['data']['name'],'LV')
        p.click('#new')
        self.assertEqual(self.counts(),(0,0))
        with TemporaryDirectory() as d:
            path = Path(d)/'draft.eon'
            path.write_text(text,encoding='utf-8')
            p.set_input_files('#file',path)
            p.wait_for_selector('#node-8')
        p.click('#more')
        self.assertEqual(json.loads(self.download('#project'))['graph'],draft)
        p.click('#layout')
        p.locator(".node_out_node-1.node_in_node-2 .main-path").click(force=True)
        p.keyboard.press('Delete')
        self.assertEqual(self.counts(),(8,5))
        p.keyboard.press('Control+z')
        self.assertEqual(self.counts(),(8,6))
        p.click('#redo')
        self.assertEqual(self.counts(),(8,5))
        p.reload()
        p.wait_for_selector('#node-8')
        self.assertEqual(self.counts(),(8,5))

    def test_four_chambers_with_two_rc_returns(self):
        # Author a runnable model using exactly three palette operations.
        p = self.page
        p.click('#new')
        p.click('[data-type="Heart"]')
        for values in [('AO','1','1.2','100'),('PA','0.12','4','60')]:
            p.click('[data-type="RC"]')
            for key,value in zip(['from','R','C','Vinit'],values):
                selector = f'#fields [name="{key}"]'
                p.fill(selector,value)
                p.press(selector,'Enter')
            self.assertEqual(p.input_value('#fields [name="from"]'),values[0])
        for source,target in [(4,9),(9,5),(8,10),(10,1)]:
            p.drag_and_drop(f"#node-{source} .output",f"#node-{target} .input")
        p.click('#layout')
        self.assertEqual(self.counts(),(10,10))
        cfg = parse_model(self.download('#save'))
        self.assertEqual([cfg['modules'][i]['to'] for i in (3,8,7,9)],['AO','RA','PA','LA'])
        p.click('#run')
        p.wait_for_selector('.res-ok')
        self.assertEqual(p.locator('.res-trace').count(),2)
        self.assertIn('心输出量',p.inner_text('.res-metrics'))
        p.click('#expand')
        self.assertTrue(p.is_visible('#results.full'))
        p.locator('.research-open').click()
        p.locator('.research-preview svg').wait_for()
        self.assertGreater(p.locator('.research-dialog').bounding_box()['width'], 700)
        p.keyboard.press('Delete')
        self.assertEqual(self.counts(), (10, 10))
        p.keyboard.press('Escape')
        self.assertTrue(p.is_visible('#results.full'))
        p.keyboard.press('Escape')
        self.assertTrue(p.is_hidden('#plot'))

    def test_stable_cycles(self):
        p = self.page
        original = parse_model(self.download("#save"))
        p.click("#settings")
        field = p.locator('[name="stable_cycles"]')
        self.assertEqual(field.input_value(), "1")
        field.fill(str(original.get("max_cycles", 80)))
        field.press("Tab")
        self.assertTrue(p.is_visible("#status.warning"))
        field.fill("3")
        field.press("Tab")
        self.assertFalse(p.is_visible("#status.warning"))
        self.assertEqual(parse_model(self.download("#save")), dict(original, stable_cycles=3))
        with p.expect_response("**/api/run", timeout=95000) as reply:
            p.click("#run")
        s = reply.value.json()["summary"]
        self.assertEqual(s["required_stable_cycles"], 3)
        p.click("#open-logs")
        self.assertIn("容积漂移",p.inner_text("#job-logs .jl-lines"))
        self.assertFalse(p.locator("#job-logs .jl-error").count())
        p.click('#job-logs [data-action="close"]')
        p.wait_for_selector(".res-trace", state="attached")
        self.assertIn(f'连续达标 {s["stable_cycles"]} 拍（需 3 拍）', p.inner_text("#result-info"))
        p.click("#collapse")
        p.click("#settings")
        field.fill("")
        field.press("Tab")
        self.assertEqual(parse_model(self.download("#save")), original)

    def test_consecutive_inspector_changes(self):
        p = self.page
        # Multiple changes in a single task deterministically catch stale
        # snapshots, independent of timer resolution or browser speed.
        p.locator('#fields').evaluate("""panel => {
            for (const [key,value] of [['Ea','2.5'],['Ep','0.09'],['Vinit','132']]) {
                const field = panel.querySelector('[name="'+key+'"]');
                field.value = value;
                field.dispatchEvent(new Event('change',{bubbles:true}));
            }
        }""")
        cfg = parse_model(self.download('#save'))
        lv = next(m for m in cfg['modules'] if m['name']=='LV')
        self.assertEqual([lv['Ea'],lv['Ep'],lv['Vinit']],[2.5,0.09,132])
        self.assertIn('2.59',p.locator('.in-preview').text_content())
        p.select_option('[name="activation"]','liang_ventricle')
        self.assertEqual(p.locator('[name="start"]').count(),0)
        p.click('#settings')
        p.fill('[name="hr"]','75')
        p.press('[name="hr"]','Tab')
        self.assertEqual(p.evaluate('document.activeElement.name'),'steps_per_cycle')
        self.assertIn('0.8 s',p.locator('.in-derived').text_content())
        self.assertIn('0.8 s',p.inner_text('#show-period'))

    def test_examples(self):
        p = self.page
        for name,path in EXAMPLES.items():
            with self.subTest(name=name):
                p.click('#examples')
                with p.expect_response('**/api/examples/'+name):
                    p.click(f'[data-example="{name}"]')
                expected = parse_model(path.read_text(encoding='utf-8'))
                p.wait_for_function("t => document.querySelector('#examples').title === t",
                                    arg=expected['title'])
                self.assertEqual(self.counts()[0],len(expected['modules']))
                self.assertEqual(parse_model(self.download("#save")),expected)
        p.set_input_files('#file',EXAMPLES['ks_simple'])
        p.wait_for_function("() => document.querySelector('#examples').title.startsWith('Korakianitis')")
        p.click('#run')
        p.wait_for_selector('.res-warn',timeout=30000)
        self.assertIn('未收敛',p.inner_text('#result-info'))
        self.assertEqual(p.locator('.res-trace').count(),2)


if __name__ == '__main__':
    unittest.main()
