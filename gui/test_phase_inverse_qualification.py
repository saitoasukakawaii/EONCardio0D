"""New qualification: two-coordinate rank, receipt and real native report UI.

No historical cases are rerun here. The analytic oracle is independent of
the solver and only describes this synthetic two-storage equilibrium.
"""
import copy
import functools
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experimental/phase-inverse-cli"))
from run_job import run_job
from test_cli import analytic_job


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture():
    job = analytic_job()
    job["backend"] = "eonopt_trust"
    job["variables"].append(dict(job["variables"][0], name="b"))
    job["observations"][0]["target"] = 20.0 / 7.0
    job["observations"][1].update(role="training", target=60.0 / 7.0)
    job["options"] = {"gradient_tolerance": 1e-8, "cg_relative_tolerance": 1e-10}
    return job


def oracle(z):
    ca, cb = 2 * math.exp(z[0]), 3 * math.exp(z[1])
    total = ca + cb
    pressure = 20 / total
    volume = ca * pressure
    # Derivatives with respect to log multipliers (scale=1).
    a, b = -pressure * ca / total, -pressure * cb / total
    c, d = volume * cb / total, -volume * cb / total
    trace = a*a + b*b + c*c + d*d
    det = a*d - b*c
    s1 = math.sqrt((trace + math.sqrt(max(0, trace*trace - 4*det*det))) / 2)
    s2 = abs(det) / s1
    # Only for independent, unit-variance observation errors in this
    # full-rank synthetic problem. Not inferred from residuals.
    covariance = [[(b*b+d*d)/(det*det), -(a*b+c*d)/(det*det)],
                  [-(a*b+c*d)/(det*det), (a*a+c*c)/(det*det)]]
    return pressure, volume, [s1, s2], covariance, [a, b]


def execute(exe, directory, name, job, expected):
    src = directory / (name + ".json")
    src.write_text(json.dumps(job), encoding="utf-8")
    out = directory / name
    assert run_job(exe, src, out, 90) == expected, load(out / "receipt.json")
    receipt = load(out / "receipt.json")
    assert receipt["status"] == ("converged" if expected == 0 else "unconverged")
    assert receipt["exit_code"] == expected and receipt["job_sha256"] == sha(out / "job.json")
    assert receipt["result_sha256"] == sha(out / "result.json")
    assert receipt["executable_sha256"] == sha(exe)
    return out, load(out / "result.json")


def verify(exe, directory):
    job = fixture()
    out, fit = execute(exe, directory, "full", job, 0)
    assert all(abs(a-b) < 2e-6 for a,b in zip(fit["coordinates"], [math.log(1.5), math.log(4/3)]))
    p, v, singular, covariance, pressure_jac = oracle(fit["coordinates"])
    rank = fit["optimizer"]["training_data_rank"]
    assert rank["rank"] == 2 and rank["nullity"] == 0
    assert all(math.isclose(a,b,rel_tol=2e-7,abs_tol=1e-9)
               for a,b in zip(rank["singular_values"], singular))
    assert abs(fit["observations"][0]["predicted"]-p) < 1e-8
    assert abs(fit["observations"][1]["predicted"]-v) < 1e-8
    assert all(math.isfinite(x) for row in covariance for x in row)
    deficient = copy.deepcopy(job)
    deficient["observations"][1]["role"] = "holdout"
    deficient["observations"][1]["target"] = 1e3
    deficient["observations"][1]["weight"] = 1e6
    weak_dir, weak = execute(exe, directory, "rank-deficient", deficient, 0)
    p, _, _, _, pressure_jac = oracle(weak["coordinates"])
    weak_rank = weak["optimizer"]["training_data_rank"]
    assert weak_rank["rank"] == 1 and weak_rank["nullity"] == 1
    assert weak_rank["full_column_condition"] is None
    assert len(weak_rank["singular_values"]) == 1
    assert math.isclose(weak_rank["singular_values"][0], math.hypot(*pressure_jac), rel_tol=2e-7)
    assert abs(p-20/7) < 1e-7 and weak["data_loss"] < 1e-12
    limited = copy.deepcopy(job)
    limited["options"]["max_evaluations"] = 1
    limited_dir, stopped = execute(exe, directory, "limited", limited, 2)
    assert stopped["status"] == "evaluation_limit" and not stopped["converged"]
    print(json.dumps({"scope": "synthetic local two-coordinate analytic oracle",
                      "full_rank": rank, "deficient_rank": weak_rank,
                      "unit_variance_conditional_covariance": covariance,
                      "covariance_rank_deficient": None}, allow_nan=False))
    return out, weak_dir, limited_dir


def browser_test(directories):
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(ROOT / "gui/static"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/phase-inverse-job.html")
            page.get_by_role("link", name="原生 0D 结果诊断").click()
            for i, directory in enumerate(directories):
                page.locator("#job").set_input_files(str(directory / "job.json"))
                page.locator("#report").set_input_files(str(directory / "result.json"))
                page.locator("#inspect").click()
                expect(page.locator("#results")).to_be_visible()
                expect(page.locator("#variables tr")).to_have_count(2)
                expect(page.locator("#rank")).to_contain_text('"rank": ' + ("1" if i == 1 else "2"))
                expect(page.locator("#summary")).to_contain_text('"converged": ' + ("false" if i == 2 else "true"))
                expect(page.locator("#plot circle")).to_have_count(2)
            page.locator("#job").set_input_files(str(directories[0] / "job.json"))
            expect(page.locator("#results")).to_be_hidden()
            # A different job with altered targets cannot be paired with this report.
            page.locator("#report").set_input_files(str(directories[1] / "result.json"))
            page.locator("#inspect").click()
            expect(page.locator("#status")).to_contain_text("核对失败")
            expect(page.locator("#results")).to_be_hidden()
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="eon-inverse-qualified-") as tmp:
        browser_test(verify(Path(sys.argv[1]).resolve(strict=True), Path(tmp)))
    print("local launch receipts, two-coordinate rank oracle, unconverged and native report UI passed")
