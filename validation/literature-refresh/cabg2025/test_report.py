"""Browser checks for the generated CABG report. Requires Playwright and Chromium."""
import argparse
import os
from pathlib import Path
import tempfile

from playwright.sync_api import sync_playwright

from common import ROOT, check
from report import build


EXERCISE = """() => {
    let n = 0;
    function verify(ok, reason) {
        if (!ok) throw new Error([reason, view, level, selection[view]].join(" "));
    }
    const choose = (control, value) => {
        $(control).value = value;
        $(control).dispatchEvent(new Event("change"));
    };
    for (const tab of $("views").children) {
        tab.click();
        for (const button of Array.from($("levels").children).slice(0,view==="base"?1:4)) {
            if (view !== "base") button.click();
            for (const b of Object.keys(options[view][1][1])) {
                choose("mode", b);
                for (const a of Object.keys(options[view][0][1])) {
                    choose("choice", a);
                    const stopped = view==="loop" && level===90 && b==="fixed";
                    verify($("optionA").hidden===stopped,"failure visibility");
                    verify(document.documentElement.scrollWidth<=innerWidth+1,"width");
                    verify($("pan").hidden===($("scroll").scrollWidth<=$("scroll").clientWidth+1),"scroll hint");
                    verify($("results").rows.length>2 && $("download").children.length>=2,"details");
                    verify(!/NaN|Infinity|undefined|\\bnull\\b/.test(document.querySelector("main").innerText),"content");
                    const chart = $("chart"), lines = chart.querySelectorAll("polyline");
                    verify(lines.length>0 && lines.length===plot.lines.length,"count");
                    for (const label of chart.querySelectorAll("text")) {
                        const r = label.getBBox();
                        verify(r.x>=-1 && r.x+r.width<=chart.clientWidth+1, "tick width");
                    }
                    for (const line of lines) {
                        verify(line.points.length>2 && !/NaN|Infinity/.test(line.getAttribute("points")),"wave");
                        const bounds = line.getBBox();
                        verify(bounds.x>=0 && bounds.y>=0 && bounds.x+bounds.width<=chart.clientWidth &&
                            bounds.y+bounds.height<=chart.clientHeight, "wave bounds");
                    }
                    if (view==="loop" && !stopped) {
                        const r = asModel(b);
                        verify($("facts").lastChild.lastChild.textContent===percent(r.q_normalized_rms),"flow RMS");
                        if (a==="pressure") verify(lines.length===(level===0?2:1),"pressure scope");
                        if (a==="bed") verify(lines.length===3,"layers");
                        if (a==="diff") verify(plot.lines[0].data.at(-1)[0]<890,"no seam extension");
                    }
                    if (stopped) verify(lines.length===1 && $("finding").textContent.includes("拒绝"),"domain");
                    if (view==="phases") {
                        const raw = observed(a);
                        verify(Math.abs(plot.split-1000*raw.split_s-({earlier:-10,later:10}[b]||0))<1.e-8,"split");
                        verify((plot.lines[0].data.at(-1)[0]===890)===(b==="periodic"),"period");
                    }
                    if (view==="base" && b==="terminal") verify($("results").rows.length===31,"Table III");
                    if (view==="sensitivity") verify($("results").rows.length===10,"assumptions");
                    n++;
                }
            }
        }
    }
    return n;
}"""


def inspect(path, chrome):
    errors, requests = [], []
    with tempfile.TemporaryDirectory() as dest, sync_playwright() as api:
        ref = Path(dest)/"report.html"
        build(ref)
        check(path.read_bytes() == ref.read_bytes(), "stale report")
        browser = api.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(offline=True, accept_downloads=True)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda r: requests.append(r.url) if not r.url.startswith(("file:", "blob:")) else None)
        page.goto(path.resolve().as_uri())
        for width in [320, 375, 640, 820, 951, 1440]:
            page.set_viewport_size({"width":width, "height":900})
            page.emulate_media(color_scheme="dark" if width in (375, 951, 1440) else "light")
            count = page.evaluate(EXERCISE)
            check(count == 233, count)
            print(width, count, "view states")
        page.reload()
        page.locator("#position").focus()
        page.keyboard.press("End")
        check("—" in page.locator("#readout").inner_text(), "outside support")
        page.keyboard.press("Home")
        page.keyboard.press("ArrowRight")
        check(page.locator("#point").inner_text() == "1 ms", "keyboard")
        for button in page.locator("#download button").all():
            with page.expect_download() as info:
                button.click()
            result = info.value
            src = next(p for p in ROOT.rglob("*") if p.is_file() and
                       p.relative_to(ROOT).as_posix().replace("/", "-") == result.suggested_filename)
            check(result.path().read_bytes() == src.read_bytes().replace(b"\r\n", b"\n"), "raw download")
        page.locator("[data-view=sensitivity]").click()
        page.locator("#position").focus()
        page.keyboard.press("ArrowLeft")
        check(page.locator("[data-level='75']").get_attribute("aria-pressed") == "true", "selected reduction")
        page.locator("[data-view=base]").click()
        page.locator("#position").focus()
        page.keyboard.press("Home")
        check("第 2 拍" in page.locator("#point").inner_text(), "beat selector")
        browser.close()
    check(not errors and not requests, (errors, requests))
    print("Keyboard, raw exports, deterministic bundle, offline requests passed.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--chromium", default=os.environ.get("EON_CHROMIUM"))
    args = p.parse_args()
    inspect(args.path, args.chromium)
