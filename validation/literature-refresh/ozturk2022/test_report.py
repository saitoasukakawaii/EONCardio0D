"""Optional Playwright functional and export tests using a local Chromium executable."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright

from common import ROOT, check, read

CHECK = """
full => {
  let checked=0;
  function verify(){
    render(true);
    function fail(reason){throw Error([reason,state.tab,$('group').value,$('choice').value,$('width').value]);}
    if(document.documentElement.scrollWidth>innerWidth || /NaN|undefined|Infinity|null/.test(document.body.innerText)) fail("text");
    if(document.querySelectorAll("nav button[aria-pressed=true]").length!==1 ||
       (!$('alternative').hidden && $('choice').disabled)) fail("switch");
    for(const node of document.querySelectorAll("table,td,select,th,button,aside,#controls"))
      if(node.clientWidth && node.scrollWidth>node.clientWidth+2) fail("overflow "+node.outerHTML.slice(0,60));
    const n=plot.layers[0].x.length;
    if(n!==Number($("cursor").max) || Object.values(dump.cols).some(c=>c.length!==n || !c.every(Number.isFinite))) fail("data");
    const [x0,x1,y0,y1]=plot.range;
    if(!(x0<x1 && y0<y1)) fail("range");
    for(const l of plot.layers){
      if(l.x.length!==l.y.length || l.x.some(x=>x<x0-1e-9 || x>x1+1e-9) ||
         l.y.some(y=>y<y0-1e-9 || y>y1+1e-9)) fail("clipped "+l.name);
    }
    if(state.tab===2 && $("choice").value!=="mean" && $("width").value==="29"){
      const q=D.filters.find(r=>r.case===$("group").value);
      if(Math.abs(maxabs(dump.cols.residual_mmhg)-q.max_mmhg)>1e-10) fail("filter");
    }
    if(state.tab===1){
      const v=D.paths.find(r=>dump.filename==="pv_"+r.panel+"_"+r.case);
      if(Math.abs(dump.cols.cumulative_path_j.at(-1)-v.path_j)>1e-10 ||
         (v.loop_j===null && $("finding").innerText.includes("闭合"))) fail("PV");
    }
    if(state.tab===3){
      const w=D.waves.find(r=>r.case===$("group").value), c=dump.cols;
      if(maxabs(c.figure_l_min.map((v,i)=>v-c.fitted_l_min[i]))>3e-6) fail("discrete");
      let sum=0;
      for(let i=1;i<n;i++) sum+=(c.time_s[i]-c.time_s[i-1])*(c.joined_l_min[i]+c.joined_l_min[i-1])/.12;
      if(Math.abs(sum-w.observed_ml)>1e-9) fail("wave");
    }
    checked++;
  }
  for(let i=0;i<4;i++) {
    tab(i);
    for(const group of $('group').options){
      $('group').value=group.value;
      for(const choice of $('choice').options){
        $('choice').value=choice.value;
        if(i===2 && choice.value!=="mean") {
          const widths=full?Array.from({length:60},(_,j)=>1+2*j):[1,29,119];
          for(const w of widths){$('width').value=w;verify();}
        }else verify();
      }
    }
  }
  return checked;
}
"""


def downloads(page, exe):
    count = 0
    for tab in range(4):
        page.locator("nav button").nth(tab).click()
        groups = page.locator("#group option").evaluate_all("os=>os.map(o=>o.value)")
        choices = page.locator("#choice option").evaluate_all("os=>os.map(o=>o.value)")
        for group in groups:
            page.select_option("#group", group)
            if tab == 0 and group.startswith("S3"):
                check(page.locator("#choice").is_disabled(), "control selection")
            for choice in choices:
                if page.locator("#choice").is_enabled():
                    page.select_option("#choice", choice)
                elif choice == choices[-1]:
                    continue
                if tab == 2:
                    page.locator("#width").evaluate(
                        "el=>{el.value=29;el.dispatchEvent(new Event('input'))}")
                page.locator("#cursor").press("End")
                check(page.locator("#cursor").input_value() == page.locator("#cursor").get_attribute("max"),
                      "keyboard selection")
                xy = page.locator("#chart").bounding_box()
                page.mouse.move(xy["x"]+.5*xy["width"], xy["y"]+.43*xy["height"])
                check(page.locator("#readout").inner_text(), "readout")
                # The local browser dropped the 11th rapid-fire export.
                # Pace the clicks in this browser test.
                page.wait_for_timeout(175)
                try:
                    with page.expect_download(timeout=3500) as item:
                        page.locator("#export").click()
                except Exception as error:
                    raise RuntimeError((count, tab, group, choice)) from error
                data = item.value.path().read_bytes()
                rows = list(csv.DictReader(data.decode().splitlines()))
                check(len(rows) == int(page.locator("#cursor").get_attribute("max"))
                      and all(math.isfinite(float(v)) for r in rows for v in r.values()), "export")
                if tab == 1:
                    cases = read(ROOT/"measured"/"paths.csv")
                    ref, = [r for r in cases if "Ozturk2022_pv_"+r["panel"]+"_"+r["case"]+".csv"
                            == item.value.suggested_filename]
                    pv = json.loads(subprocess.check_output([exe, "pv", "pressure_mmhg", "volume_ml"],
                                                            input=data))
                    check(abs(pv["path_work_j"]-float(ref["path_j"])) < 1.e-10, "C++ export")
                count += 1
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("html", type=Path)
    p.add_argument("--trace", type=Path, required=True)
    p.add_argument("--screens", type=Path)
    args = p.parse_args()
    if args.screens:
        args.screens.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("EON_CHROMIUM"), headless=True)
        total, exports = 0, 0
        for width in (1210, 960, 880, 690, 560, 390, 320):
            page = browser.new_page(viewport=dict(width=width, height=990), offline=True,
                                    color_scheme="dark" if width in (960, 390, 320) else "light")
            errors = []
            def capture(e):
                print("Page error", str(e), flush=True)
                errors.append(str(e))
            page.on("pageerror", capture)
            page.on("console", lambda msg: capture(msg.text) if msg.type == "error" else None)
            page.goto(args.html.resolve().as_uri())
            total += page.evaluate(CHECK, width in (1210, 320))
            if width == 1210:
                exports += downloads(page, args.trace.resolve())
            if args.screens:
                for tab in range(4):
                    page.locator("nav button").nth(tab).click()
                    if tab == 2:
                        page.select_option("#choice", "difference")
                    page.screenshot(path=args.screens/f"{width}-{tab}.png")
            check(not errors, errors)
            page.close()
        browser.close()
        check(exports == 49, exports)
        print(f"Offline Ozturk viewer: {total} states and {exports} CSVs across seven widths")


if __name__ == "__main__":
    main()
