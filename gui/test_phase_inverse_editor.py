"""Exercise real editor downloads against the accepted native inverse CLI."""
import argparse
import copy
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect


def run_cli(exe, job, exit_code):
    proc = subprocess.run([str(exe), str(job)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=90)
    assert proc.returncode == exit_code, (proc.returncode, proc.stderr)
    return json.loads(proc.stdout)


def upload(page, raw):
    page.locator("#job-file").set_input_files(
        {"name": "job.json", "mimeType": "application/json", "buffer": raw.encode("utf-8")})


def download(page, path):
    with page.expect_download() as event:
        page.locator("#export").click()
    event.value.save_as(str(path))
    return json.loads(path.read_text(encoding="utf-8"))


def test_editor(exe):
    static = Path(__file__).resolve().parent/"static"
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(static))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="eon-inverse-editor-") as temp, sync_playwright() as pw:
            directory = Path(temp)
            browser = pw.chromium.launch()
            page = browser.new_page(accept_downloads=True)
            page.on("dialog", lambda dialog: dialog.accept())
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/home.html")
            page.get_by_role("link", name="编辑反演任务").click()
            expect(page.locator("#status")).to_have_attribute("data-state", "ready")
            expect(page.locator("#variables tr")).to_have_count(1)
            expect(page.locator("#observations tr")).to_have_count(2)
            native_path = directory/"native.json"
            native = download(page, native_path)
            result = run_cli(exe, native_path, 0)
            assert result["backend"] == "native_adjoint" and result["converged"]
            assert abs(result["coordinates"][0]-__import__("math").log(1.5)) < 2e-6

            upload(page, '{"schema_version":1,"schema_version":1}')
            expect(page.locator("#status")).to_contain_text("重复 JSON 键")
            expect(page.locator("#observations tr")).to_have_count(2)
            page.locator("#model").fill("{}")
            page.locator("#check").click()
            expect(page.locator("#status")).to_contain_text("未应用")
            page.locator("#apply-model").click()
            expect(page.locator("#status")).to_have_attribute("data-state", "error")
            page.locator("#example").click()
            expect(page.locator("#status")).to_have_attribute("data-state", "ready")

            page.get_by_label("max_backtracks", exact=True).fill("4")
            page.get_by_label("max_evaluations", exact=True).fill("100")
            page.locator("#backend").select_option("eonopt_matrix_free_trust")
            expect(page.locator("#status")).to_have_attribute("data-state", "ready")
            expect(page.get_by_label("max_backtracks", exact=True)).to_have_count(0)
            expect(page.get_by_label("max_evaluations", exact=True)).to_have_value("100")
            page.locator("#add-observation").click()
            expect(page.get_by_label("观测 3 角色", exact=True)).to_have_value("holdout")
            expect(page.get_by_label("观测 3 权重", exact=True)).to_have_value("0")
            page.get_by_label("观测 3 观测值", exact=True).fill("10000")
            page.get_by_label("观测 3 权重", exact=True).fill("100")
            matrix_path = directory/"matrix.json"
            matrix = download(page, matrix_path)
            assert matrix["observations"][2]["role"] == "holdout"
            assert matrix["options"] == {"max_evaluations": 100}
            result = run_cli(exe, matrix_path, 0)
            assert result["backend"] == "eonopt_matrix_free_trust" and result["converged"]
            assert abs(result["coordinates"][0]-__import__("math").log(1.5)) < 2e-6
            assert result["optimizer"]["training_data_rank"] is None

            # Load an actual 4096-row job and check paginated edits survive.
            capacity = copy.deepcopy(native)
            capacity["backend"] = "eonopt_matrix_free_trust"
            capacity["options"] = {"max_evaluations": 1}
            original = capacity["observations"][0]
            for i in range(4096-len(capacity["observations"])):
                row = dict(original, id=f"train_{i}", step=i % 41)
                capacity["observations"].append(row)
            n = sum(o["role"] == "training" for o in capacity["observations"])
            for row in capacity["observations"]:
                if row["role"] == "training":
                    row["weight"] = 1.0/n
            upload(page, json.dumps(capacity, separators=(",", ":")))
            expect(page.locator("#status")).to_have_attribute("data-state", "ready")
            expect(page.locator("#observations tr")).to_have_count(25)
            expect(page.locator("#counts")).to_contain_text("总观测 4096 / 4096")
            page.locator("#next").click()
            expect(page.get_by_label("观测 26 ID", exact=True)).to_have_value("train_23")
            page.get_by_label("观测 26 ID", exact=True).fill("edited_on_page_two")
            page.locator("#prev").click()
            page.locator("#next").click()
            expect(page.get_by_label("观测 26 ID", exact=True)).to_have_value("edited_on_page_two")
            capacity_path = directory/"capacity.json"
            final_job = download(page, capacity_path)
            assert len(final_job["observations"]) == 4096
            assert final_job["observations"][25]["id"] == "edited_on_page_two"
            result = run_cli(exe, capacity_path, 2)
            assert result["status"] == "evaluation_limit" and result["evaluations"] == 1
            assert len(result["observations"]) == 4096
            page.locator("#backend").select_option("native_adjoint")
            expect(page.locator("#status")).to_have_attribute("data-state", "error")
            expect(page.locator("#counts")).to_contain_text("总观测 4096 / 256")
            assert not errors, errors
            browser.close()
            print("native editor exports: analytic native/matrix-free fits, holdout, atomic import, "
                  "4096-row pagination and real CLI capacity passed")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    test_editor(args.executable.resolve(strict=True))
