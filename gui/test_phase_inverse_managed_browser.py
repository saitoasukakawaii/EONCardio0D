"""New task lifecycle browser tests: lost response and native execution.

The lost-response case uses a deterministic runner fixture, not a solver.
The optional executable smoke uses one new small analytic job.
"""
import argparse
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect
from phase_inverse_tasks import TaskStore
from phase_inverse_server import LocalServer
from test_phase_inverse_tasks import fake_runner
from test_cli import analytic_job


@contextmanager
def service(root, exe):
    store = TaskStore(root, exe, 60)
    with LocalServer(0, store) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server, store
        finally:
            server.shutdown()
            thread.join(5)
            store.close()


def upload(page, job):
    page.locator("#job").set_input_files({
        "name": "job.json", "mimeType": "application/json",
        "buffer": json.dumps(job).encode()})


def lost_response(browser, root):
    release, entered, calls = threading.Event(), threading.Event(), []
    with patch("phase_inverse_tasks.run_job", fake_runner(release, entered, calls)):
        with service(root, Path(sys.executable)) as (server, store):
            page = browser.new_page(accept_downloads=True)
            page.on("dialog", lambda dialog: dialog.accept())
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(server.origin)
            upload(page, analytic_job())
            expect(page.locator("#submit")).to_be_enabled()

            def lost(route):
                if route.request.method == "POST":
                    response = route.fetch()
                    assert response.status == 200
                    route.abort()
                else:
                    route.continue_()

            page.route("**/api/jobs/*", lost)
            page.locator("#submit").click()
            expect(page.locator("#status")).to_contain_text("未确认提交成功")
            assert entered.wait(5) and len(calls) == 1
            original = calls[0]
            expect(page.locator("#current")).to_contain_text(original)
            page.unroute("**/api/jobs/*", lost)
            page.reload()
            expect(page.locator("#status")).to_contain_text("上次提交状态未确认")
            expect(page.locator("#submit")).to_be_disabled()
            page.locator("#reconnect").click()
            expect(page.locator("#status")).to_contain_text("原任务已找到")
            expect(page.locator("#jobs tr")).to_have_count(1)
            assert calls == [original]
            page.get_by_role("button", name="请求取消").click()
            expect(page.locator("#jobs")).to_contain_text("已取消", timeout=10000)
            assert store.status(original)["state"] == "cancelled"
            assert "result.json" not in store.status(original)["files"]
            with page.expect_download() as event:
                page.get_by_role("button", name="receipt.json", exact=True).click()
            receipt = json.loads(Path(event.value.path()).read_bytes())
            assert receipt["status"] == "cancelled"
            page.reload()
            expect(page.locator("#jobs")).to_contain_text("已取消")
            assert calls == [original] and not errors, errors
            page.close()


def real_native(browser, root, exe):
    with service(root, exe) as (server, store):
        page = browser.new_page(accept_downloads=True)
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(server.origin)
        job = analytic_job()
        # New managed-path smoke target, not a replay of the accepted fit.
        job["observations"][0]["target"] = 20.0/5.4
        job["observations"][1]["target"] = 20.0*2.4/5.4
        upload(page, job)
        expect(page.locator("#submit")).to_be_enabled()
        page.locator("#submit").click()
        expect(page.get_by_role("button", name="result.json", exact=True)).to_be_visible(timeout=90000)
        expect(page.locator("#jobs")).to_contain_text("收敛")
        assert len(store.list()) == 1 and store.list()[0]["state"] == "converged"
        with page.expect_download() as event:
            page.get_by_role("button", name="result.json", exact=True).click()
        report = json.loads(Path(event.value.path()).read_bytes())
        assert report["converged"]
        assert abs(report["coordinates"][0] - math.log(1.2)) < 2e-6
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        lost_response(browser, Path(tmp) / "lost")
        if args.exe:
            real_native(browser, Path(tmp) / "real", args.exe.resolve(strict=True))
        browser.close()
    print("managed inverse original-ID reconnect, cancellation and downloads: PASS")


if __name__ == "__main__":
    main()
