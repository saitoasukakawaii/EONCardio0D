"""Optional local Chromium checks for Curcio figures, controls and exports."""
import argparse
import csv
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from tables import require

SWEEP = """
(full) => {
 let count = 0;
 function verify(length) {
   render();
   const fail = reason => { throw Error(reason+JSON.stringify(state)); };
   if (document.documentElement.scrollWidth > innerWidth ||
       document.querySelectorAll('nav [aria-pressed=true]').length !== 1 ||
       /NaN|Infinity|undefined|null/.test(document.body.innerText)) fail("layout");
   for (const table of document.querySelectorAll("table")) {
     if (table.scrollWidth > table.clientWidth+1 ||
         table.clientWidth > table.parentElement.clientWidth+1) fail("table");
     for (const cell of table.querySelectorAll("td")) {
       if (cell.scrollWidth > cell.clientWidth+1) fail("cell");
       const walker=document.createTreeWalker(cell,NodeFilter.SHOW_TEXT);
       while(walker.nextNode()) {
         const node=walker.currentNode;
         if(!/[0-9]/.test(node.data))continue;
         const range=document.createRange();range.selectNodeContents(node);
         if(range.getClientRects().length>1)fail("number split");
       }
     }
   }
   if (downloadRows.length !== length+1 || downloadRows.some(r=>r.length!==downloadRows[0].length))
     fail("download");
   for (const select of document.querySelectorAll("select")) {
     if(select.value!==state[select.id]) fail("picker");
   }
   if(state.tab!=="sensitivity") {
     if(!el("reading").innerText.trim() || !el("trace").width) fail("cursor");
     if(count%53===0) {
       const c=el("trace"), pixels=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
       let ink=0;
       for(let j=3;j<pixels.length;j+=44) ink+=pixels[j]>0;
       if(ink<50) fail("blank");
     }
   }
   count++;
 }
 const subjects=full?Object.keys(groups):["4"];
 for(const s of subjects) {
   state.subject=s;
   for(const k of Object.keys(channels)) {
     state.channel=k;
     state.tab="curves";
     for(const m of Object.keys(settings)) {
       state.mode=m;verify(501);
       el("toPeak").click();
       const row=D.curves.find(r=>r.channel===k && r.subject===+s && r.phase==="all" && r.mode===m);
       if(+el("cursor").value!==row.peak_min)throw Error("peak");
     }
     state.tab="cost";
     for(const method of Object.keys(types))for(const cost of ["J","J_nobase"]) {
       state.method=method;state.cost=cost;
       verify(D.axes.find(a=>a.subject===+s&&a.channel===k).count);
       el("toFirst").click();
       if(!el("reading").innerText.includes("未计入") && ["solid","raw"].includes(method))
         throw Error("left boundary");
     }
   }
   state.tab="startup";
   for(const m of ["nominal","no_refill","baseline"]) for(const k of Object.keys(D.limits))
    for(const grid of Object.keys(grids)) for(const slot of ["start","entry","exit"]) {
     state.metric=k;state.stepMode=m;state.grid=grid;state.window=slot;
     verify(slot==="start"?51:101);
   }
 }
 state.tab="sensitivity";
 for(const sample of ["raw","integer"])for(const rule of Object.keys(rules))
  for(const k of (full?Object.keys(parameters):["vv_min","work_max"])) {
   state.sample=sample;state.rule=rule;state.parameter=k;verify(16);
  }
 return count;
}
"""

def test(browser, path, width, shots):
    dark = width in (900, 320)
    page = browser.new_page(viewport={"width": width, "height": 975},
                            color_scheme="dark" if dark else "light", offline=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.goto(path.resolve().as_uri())

    def export(n):
        with page.expect_download() as answer:
            page.click("#save")
        with answer.value.path().open(encoding="utf8", newline="") as f:
            result = list(csv.DictReader(f))
        require(len(result) == n, "download size")
        return result

    def show(tab):
        page.click(f"nav [data-tab='{tab}']")
        if shots:
            page.screenshot(path=shots / f"{tab}-{width}.png", full_page=True)

    show("curves")
    require("11 / 12" in page.inner_text("#summary") and "397" in page.inner_text("#aside"),
            "opening result")
    ref = export(501)
    require(abs(float(ref[-1]["hr_upper"])-131.9353033) < 1e-6 and
            abs(float(ref[-1]["solid"])-148.599616) < 1e-6, "bounds")
    page.click("#toPeak")
    require(page.input_value("#cursor") == "446", "HR peak")
    page.locator("#cursor").press("ArrowLeft")
    require(page.input_value("#cursor") == "445", "keyboard")
    page.click(".cell[data-group='2'][data-key='co']")
    page.select_option("#mode", "no_refill")
    require("6 / 12" in page.inner_text("#summary") and page.input_value("#subject") == "2",
            "alternative model")
    page.select_option("#subject", "4")
    show("startup")
    trial = export(51)
    require(abs(float(trial[1]["reference_pa"])-72.676195694) < 1e-7, "probe")
    page.click("button[data-grid='100']")
    require("3 / 51" in page.inner_text("#summary"), "transient excess")
    page.select_option("#window", "entry")
    require(float(export(101)[50]["minute"]) == 33.3, "event alignment")
    show("cost")
    page.select_option("#channel", "hr")
    data = export(37)
    require(data[0]["used"] == "0" and data[0]["contribution"] == "", "extrapolation")
    page.click("button[data-method='integer']")
    require("2.67058" in page.inner_text("#summary"), "different times")
    show("sensitivity")
    require(export(16)[0]["parameter"] == "vv_min", "sensitivity ranking")
    page.click("button[data-field='hr_min']")
    require("初值为 0" in page.inner_text("#primary"), "zero perturbation")
    full = width in (1440, 320)
    count = page.evaluate(SWEEP, full)
    require(count == (880 if full else 200) and not errors, str(errors))
    print(width, count, "states and 5 exports", flush=True)
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("EON_CHROMIUM"))
        try:
            for width in [1440, 900, 702, 390, 320]:
                test(browser, args.report, width, args.screenshots)
        finally:
            browser.close()
