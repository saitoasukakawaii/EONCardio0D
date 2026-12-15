"""Beginner guide regression through the real loopback workbench.

These are UI fixtures, not numerical validation: every unexpected POST is
blocked, and the compile/job responses used below are synthetic. No solver is
started. Run with ``python gui/test_onboarding_browser.py`` after installing
Playwright Chromium; EON_TEST_BROWSER may name an existing browser executable.
EON_ONBOARDING_SCREENSHOTS optionally saves a few synthetic-fixture screenshots
for visual review; it does not capture user projects or external pages.
"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unittest

from playwright.sync_api import expect, sync_playwright

from server import ModelServer
from test_multiscale_browser import historical_zip_fixture


STATIC = Path(__file__).parent / "static"


class OnboardingBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        options = {}
        if os.environ.get("EON_TEST_BROWSER"):
            options["executable_path"] = os.environ["EON_TEST_BROWSER"]
        try:
            cls.browser = cls.pw.chromium.launch(**options)
        except Exception:
            cls.pw.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    @contextmanager
    def workbench(self, *, available=True, compiler=True, path="/multiscale.html",
                  viewport=None, init_script=None, routes=None):
        with tempfile.TemporaryDirectory() as tmp:
            with ModelServer(0, Path(tmp) / "not-built") as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                context = self.browser.new_context(
                    viewport=viewport or {"width": 1440, "height": 1000},
                    accept_downloads=True, reduced_motion="reduce")
                page = context.new_page()
                page.set_default_timeout(6000)
                audit = {"errors": [], "posts": [], "downloads": [], "templates": []}
                page.on("pageerror", lambda error: audit["errors"].append(str(error)))
                page.on("download", lambda download: audit["downloads"].append(download.suggested_filename))

                def record(request):
                    if request.method == "POST":
                        audit["posts"].append(request.url)
                    if re.search(r"/multiscale-[^/]+\.json$", request.url):
                        audit["templates"].append(request.url)

                page.on("request", record)
                page.on("dialog", lambda dialog: dialog.accept())

                def no_native(route):
                    if route.request.method == "POST":
                        route.fulfill(status=409, json={"error": "unexpected POST in onboarding UI fixture"})
                    else:
                        route.continue_()

                # Even if a regression submits work, it cannot reach a real
                # executable supplied by an outer native-qualification job.
                page.route("**/api/**", no_native)
                page.route("**/api/multiscale", lambda route: route.fulfill(json={
                    "available": available, "compiler_available": compiler,
                    "inverse_available": False, "global_available": False,
                    "campaign_service_id": server.mixed_jobs.service_id}))
                if routes:
                    routes(page, server)
                if init_script:
                    page.add_init_script(init_script)
                origin = f"http://127.0.0.1:{server.server_port}"
                try:
                    page.goto(origin + path)
                    if path.startswith("/multiscale.html"):
                        expect(page.locator("#onboarding-open")).to_be_visible()
                        expect(page.locator("#nodes .node")).to_have_count(5)
                    yield page, audit, origin
                    self.assertEqual(audit["errors"], [])
                    self.assertEqual(server.mixed_jobs.jobs, {})
                finally:
                    context.close()
                    server.shutdown()
                    worker.join(5)

    def expect_step(self, page, step):
        expect(page.locator("#onboarding-card")).to_be_visible()
        expect(page.locator("#onboarding-card")).to_have_attribute("data-step", str(step))
        expect(page.locator("#onboarding-progress")).to_contain_text(str(step))
        expect(page.locator("#onboarding-progress")).to_contain_text("6")

    def go_to_step(self, page, step):
        current = int(page.locator("#onboarding-card").get_attribute("data-step"))
        while current != step:
            page.locator("#onboarding-next" if current < step else "#onboarding-back").click()
            current += 1 if current < step else -1
            self.expect_step(page, current)

    def saved_document(self, page, button="save-workspace"):
        with page.expect_download() as event:
            page.locator("#" + button).click()
        return json.loads(Path(event.value.path()).read_text(encoding="utf-8"))

    def screenshot(self, page, name):
        directory = os.environ.get("EON_ONBOARDING_SCREENSHOTS")
        if directory:
            destination = Path(directory)
            destination.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(destination / (name + ".png")), animations="disabled")

    def test_six_steps_preserve_user_workspace_without_implicit_actions(self):
        """Reading, backtracking and locating cannot replace or submit a model."""
        graph = json.loads((STATIC / "multiscale-example.json").read_text())
        graph["nodes"][0]["params"]["P"] = 83.25
        graph["nodes"][1]["x"] = 243
        workspace = {"format": "eon-multiscale-workspace", "schema_version": 1,
                     "graph": graph, "layout": {"routing": "straight", "groups": [{
                         "id": "group_1", "name": "用户已编辑的入口", "members": ["source", "inR"]}]}}
        with self.workbench() as (page, audit, _):
            page.locator("#onboarding-dismiss").click()
            page.locator("#file").set_input_files({
                "name": "user-workspace.json", "mimeType": "application/json",
                "buffer": json.dumps(workspace).encode()})
            expect(page.locator("#file")).to_have_value("")
            before = self.saved_document(page)
            self.assertEqual(before["graph"]["nodes"][0]["params"]["P"], 83.25)
            page.evaluate("localStorage.setItem('onboarding-test-user-setting','keep')")
            downloads = len(audit["downloads"])
            templates = list(audit["templates"])
            page.locator("#onboarding-open").click()
            self.expect_step(page, 1)
            page.locator("#onboarding-next").focus()
            page.keyboard.press("Control+z")
            expect(page.locator('.node[data-node-id="inR"]')).to_have_css("left", "243px")
            page.keyboard.press("Control+y")
            page.keyboard.press("Delete")
            for step in range(1, 7):
                self.expect_step(page, step)
                page.locator("#onboarding-locate").click()
                if step < 6:
                    page.locator("#onboarding-next").click()
            self.go_to_step(page, 2)
            self.go_to_step(page, 6)
            page.locator("#onboarding-next").click()
            expect(page.locator("#onboarding-card")).to_be_hidden()
            self.assertEqual(audit["posts"], [])
            self.assertEqual(audit["templates"], templates)
            self.assertEqual(len(audit["downloads"]), downloads)
            self.assertEqual(page.evaluate("localStorage.getItem('onboarding-test-user-setting')"), "keep")
            self.assertEqual(self.saved_document(page), before)

    def test_invitation_replay_keyboard_focus_and_home_entry(self):
        with self.workbench() as (page, audit, origin):
            expect(page.locator("#onboarding-invite")).to_be_visible()
            expect(page.locator("#onboarding-card")).to_be_hidden()
            self.assertFalse(page.evaluate("!!document.activeElement?.closest('#onboarding-invite')"))
            self.screenshot(page, "first-visit")
            page.locator("#onboarding-dismiss").click()
            page.reload()
            expect(page.locator("#onboarding-open")).to_be_visible()
            expect(page.locator("#onboarding-invite")).to_be_hidden()
            page.locator("#onboarding-open").focus()
            page.keyboard.press("Enter")
            self.expect_step(page, 1)
            self.assertTrue(page.evaluate("!!document.activeElement?.closest('#onboarding-card')"))
            page.locator("#onboarding-next").focus()
            page.keyboard.press("Enter")
            self.expect_step(page, 2)
            page.keyboard.press("Escape")
            expect(page.locator("#onboarding-card")).to_be_hidden()
            expect(page.locator("#onboarding-open")).to_be_focused()
            page.locator("#onboarding-open").click()
            self.expect_step(page, 2)
            page.locator("#onboarding-close").click()
            expect(page.locator("#onboarding-open")).to_be_focused()
            page.goto(origin + "/home.html")
            entry = page.get_by_role("link", name=re.compile(r"第一次使用？\s*开始 6 步引导"))
            expect(entry).to_have_attribute("href", "/multiscale.html?guide=1")
            self.screenshot(page, "home")
            entry.click()
            self.expect_step(page, 1)
            self.assertNotIn("guide=", page.url)
            page.keyboard.press("Escape")
            expect(page.locator("#onboarding-card")).to_be_hidden()
            expect(page.locator("#onboarding-open")).to_be_focused()
            self.assertEqual(audit["posts"], [])

    def test_storage_denial_and_missing_runtime_leave_guidance_usable(self):
        denied_storage = """(() => {
            const get = Storage.prototype.getItem, set = Storage.prototype.setItem;
            Storage.prototype.getItem = function(key) {
                if (key === 'eon-mixed-onboarding-v1') throw new DOMException('blocked','SecurityError');
                return get.call(this, key);
            };
            Storage.prototype.setItem = function(key, value) {
                if (key === 'eon-mixed-onboarding-v1') throw new DOMException('full','QuotaExceededError');
                return set.call(this, key, value);
            };
        })();"""
        with self.workbench(available=False, compiler=False, path="/multiscale.html?guide=1",
                            init_script=denied_storage) as (page, audit, _):
            self.go_to_step(page, 3)
            expect(page.locator("#check")).to_be_disabled()
            expect(page.locator("#onboarding-state")).to_contain_text(re.compile(r"未配置|不可用|尚未|缺少"))
            page.locator("#onboarding-locate").click()
            self.go_to_step(page, 4)
            expect(page.locator("#run")).to_be_disabled()
            expect(page.locator("#onboarding-state")).to_contain_text(re.compile(r"未配置|不可用|尚未|缺少"))
            page.locator("#onboarding-locate").click()
            self.go_to_step(page, 6)
            page.locator("#onboarding-next").click()
            expect(page.locator("#onboarding-card")).to_be_hidden()
            page.locator("#onboarding-open").click()
            self.expect_step(page, 1)
            # A removed/hidden target must not strand the reader or make a
            # stale highlight point at an unrelated control.
            page.locator("#example").evaluate("element => element.remove()")
            page.locator("#onboarding-locate").click()
            expect(page.locator("#onboarding-spotlight")).to_have_attribute("data-target", "status")
            expect(page.locator("#onboarding-target-message")).to_contain_text("当前区域暂不可用")
            expect(page.locator("#status")).to_be_focused()
            self.go_to_step(page, 2)
            self.assertEqual(audit["posts"], [])
            self.assertEqual(audit["downloads"], [])

    def test_compile_feedback_requires_real_check_and_expires_on_edit(self):
        requests = []

        def routes(page, _):
            def compile_reply(route):
                requests.append(route.request.post_data_json)
                if len(requests) == 1:
                    route.fulfill(json={"manifest": {"domains": [{"dimension": "0d",
                        "config": {"modules": [{"name": "source"}]}, "ports": ["source:p"]}], "junctions": []}})
                else:
                    route.fulfill(status=400, json={"error": "synthetic compile refusal"})
            page.route("**/api/multiscale/compile", compile_reply)

        with self.workbench(path="/multiscale.html?guide=1", routes=routes) as (page, audit, _):
            self.go_to_step(page, 3)
            unchecked = page.locator("#onboarding-state").inner_text()
            self.go_to_step(page, 4)
            self.go_to_step(page, 3)
            expect(page.locator("#onboarding-state")).to_have_text(unchecked)
            self.assertEqual(requests, [])
            page.locator("#onboarding-locate").click()
            page.locator("#check").click()
            expect(page.locator("#status")).to_contain_text("拓扑编译通过")
            expect(page.locator("#onboarding-state")).to_contain_text(re.compile(r"已通过拓扑检查|拓扑检查通过"))
            expect(page.locator("#onboarding-state")).to_have_attribute("data-tone", "ready")
            self.assertEqual(len(requests), 1)
            duration = page.locator('#settings input[data-setting="duration_s"]')
            duration.fill("0.006")
            duration.press("Tab")
            expect(page.locator("#manifest")).to_be_disabled()
            expect(page.locator("#onboarding-state")).to_have_text(unchecked)
            expect(page.locator("#onboarding-state")).to_have_attribute("data-tone", "info")
            page.locator("#onboarding-locate").click()
            page.locator("#check").click()
            expect(page.locator("#status")).to_contain_text("synthetic compile refusal")
            expect(page.locator("#manifest")).to_be_disabled()
            expect(page.locator("#onboarding-state")).to_have_text(unchecked)
            self.assertEqual(len(requests), 2)
            self.assertEqual(requests[1]["graph"]["settings"]["duration_s"], 0.006)
            self.assertEqual(len(audit["posts"]), 2)

    def test_native_dialog_pauses_guide_and_running_job_is_not_resubmitted(self):
        job_id = "b" * 32
        job_state = {"status": "running", "progress": "synthetic running UI fixture", "stage": "native"}

        def routes(page, _):
            page.route("**/api/multiscale/jobs", lambda route: route.fulfill(json={"id": job_id}))
            page.route("**/api/multiscale/jobs/" + job_id, lambda route: route.fulfill(json={"id": job_id, **job_state}))

        with self.workbench(path="/multiscale.html?guide=1", routes=routes) as (page, audit, _):
            self.go_to_step(page, 2)
            page.locator("#case-library-open").click()
            expect(page.locator("#case-library")).to_be_visible()
            expect(page.locator("#onboarding-card")).to_be_hidden()
            expect(page.locator("#onboarding-spotlight")).to_be_hidden()
            page.keyboard.press("Escape")
            expect(page.locator("#case-library")).to_be_hidden()
            self.expect_step(page, 2)
            self.go_to_step(page, 4)
            page.locator("#onboarding-locate").click()
            self.assertEqual(audit["posts"], [])
            page.locator("#run").click()
            expect(page.locator("#status")).to_contain_text("synthetic running UI fixture")
            expect(page.locator("#run")).to_be_disabled()
            expect(page.locator("#onboarding-state")).to_contain_text(re.compile(r"运行中|进行中|正在|已提交"))
            self.go_to_step(page, 6)
            expect(page.locator("#save-workspace")).to_be_disabled()
            expect(page.locator("#onboarding-state")).to_contain_text(re.compile(r"等待|完成后|结束后|运行中|进行中|正在"))
            self.go_to_step(page, 4)
            page.locator("#onboarding-locate").click()
            self.assertEqual(len(audit["posts"]), 1)
            self.assertTrue(audit["posts"][0].endswith("/api/multiscale/jobs"))
            job_state.update(status="cancelled", progress="synthetic stopped UI fixture")
            expect(page.locator("#run")).to_be_enabled()
            self.expect_step(page, 4)
            self.assertEqual(audit["downloads"], [])

    def test_historical_readonly_guide_preserves_original_graph(self):
        fixture = json.loads((STATIC / "multiscale-imported_tree.json").read_text())
        with self.workbench() as (page, audit, _):
            page.locator("#onboarding-dismiss").click()
            original = page.evaluate("""async graph => {
                const {restoreGraph} = await import('/multiscale_model.js');
                return restoreGraph(graph, await (await fetch('/multiscale-catalog.json')).json());
            }""", fixture)
            tree = next(node for node in original["nodes"] if node["type"] == "Network1D")
            del tree["params"]["config"]["solver"]["couplingConservativeJunctions"]
            raw, _ = historical_zip_fixture(original, "c" * 32)
            page.locator("#offline-evidence-file").set_input_files({
                "name": "historical.zip", "mimeType": "application/zip", "buffer": raw})
            expect(page.locator("#status")).to_contain_text("已打开历史只读证据")
            before = self.saved_document(page, "save")
            self.assertEqual(before, original)
            downloads = len(audit["downloads"])
            page.locator("#onboarding-open").click()
            self.go_to_step(page, 3)
            expect(page.locator("#onboarding-state")).to_contain_text("只读")
            page.locator("#onboarding-locate").click()
            expect(page.locator("#check")).to_be_disabled()
            self.go_to_step(page, 4)
            expect(page.locator("#onboarding-state")).to_contain_text("只读")
            page.locator("#onboarding-locate").click()
            expect(page.locator("#run")).to_be_disabled()
            self.go_to_step(page, 6)
            expect(page.locator("#onboarding-description")).to_contain_text(re.compile(r"ZIP|证据"))
            page.locator("#onboarding-next").click()
            self.assertEqual(len(audit["downloads"]), downloads)
            self.assertEqual(audit["posts"], [])
            self.assertEqual(self.saved_document(page, "save"), before)
            expect(page.locator("#offline-evidence-notice")).to_contain_text("历史血管树只读视图")
            expect(page.locator("#run")).to_be_disabled()

    def test_coach_geometry_and_highlight_do_not_block_target(self):
        for viewport in [{"width": 1440, "height": 900}, {"width": 390, "height": 844}]:
            with self.subTest(viewport=viewport), self.workbench(
                    path="/multiscale.html?guide=1", viewport=viewport) as (page, audit, _):
                for step in range(1, 7):
                    self.expect_step(page, step)
                    page.locator("#onboarding-locate").click()
                    box = page.locator("#onboarding-card").bounding_box()
                    self.assertIsNotNone(box)
                    self.assertGreaterEqual(box["x"], 0)
                    self.assertGreaterEqual(box["y"], 0)
                    self.assertLessEqual(box["x"] + box["width"], viewport["width"] + 1)
                    self.assertLessEqual(box["y"] + box["height"], viewport["height"] + 1)
                    spotlight = page.locator("#onboarding-spotlight")
                    expect(spotlight).to_have_css("pointer-events", "none")
                    target_id = spotlight.get_attribute("data-target")
                    self.assertTrue(target_id)
                    target = page.locator("#" + target_id)
                    expect(target).to_be_visible()
                    self.assertTrue(page.evaluate("""id => {
                        const node = document.getElementById(id), rect = node.getBoundingClientRect();
                        const x = Math.max(0, Math.min(innerWidth - 1, rect.x + rect.width / 2));
                        const y = Math.max(0, Math.min(innerHeight - 1, rect.y + rect.height / 2));
                        return !document.elementFromPoint(x, y)?.closest('#onboarding-card');
                    }""", target_id), "guide card covers the target's visible centre")
                    if viewport["width"] > 600:
                        self.screenshot(page, f"desktop-step-{step}")
                    else:
                        self.screenshot(page, f"narrow-step-{step}")
                    if step < 6:
                        page.locator("#onboarding-next").click()
                if viewport["width"] < 600:
                    # Real resize events exercise the window/visualViewport
                    # listeners, and a short viewport forces content scrolling.
                    page.set_viewport_size({"width": 390, "height": 480})
                    self.go_to_step(page, 1)
                    content = page.locator("#onboarding-card .onboarding-content")
                    scrolled = content.evaluate("""element => {
                        element.scrollTop = element.scrollHeight;
                        return element.scrollTop;
                    }""")
                    self.assertGreater(scrolled, 0, "short viewport must exercise actual content scrolling")
                    page.locator("#onboarding-next").click()
                    self.expect_step(page, 2)
                    expect(content).to_have_js_property("scrollTop", 0)
                    expect(page.locator("#onboarding-title")).to_be_in_viewport()
                self.assertEqual(audit["posts"], [])
                self.assertEqual(audit["downloads"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
