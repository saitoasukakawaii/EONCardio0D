"""Optional offline Chromium checks of every selector, numeric agreement and exports."""
import argparse
import csv
import math
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check

VERIFY = """
() => {
    const $=id=>document.getElementById(id);
    const rows=JSON.parse($("dataset").textContent).rows;
    const keys=id=>Array.from($(id).options,o=>o.value);
    const change=(id,v)=>{$(id).value=v;$(id).dispatchEvent(new Event("change"));};
    let count=0;
    for(const button of document.querySelectorAll("[data-tab]")){
        button.click();
        const tab=button.dataset.tab;
        $("methodLabel").click();
        for(const s of tab==="figure"?[""]:keys("source")){
            if(s)change("source",s);
            for(const m of tab==="figure"?[""]:keys("mode")){
                if(m)change("mode",m);
                for(const k of keys("field")){
                    change("field",k);
                    function fail(what){throw Error([innerWidth,tab,s,m,k,what]);}
                    if(document.documentElement.scrollWidth>innerWidth||
                        /NaN|undefined|Infinity|null/.test(document.body.innerText)) fail("content");
                    if(!document.querySelector("#method table"))fail("method");
                    if(tab==="ks"){
                        if(document.querySelectorAll(".pair").length!==2||
                            $("table").querySelectorAll("tbody tr").length!==6)fail("interface");
                    }else{
                        for(const id of ["mainChart","residual"]){
                            const box=$(id).getBoundingClientRect();
                            for(const text of $(id).querySelectorAll("text")){
                                const rect=text.getBoundingClientRect();
                                if(rect.left<box.left-1||rect.right>box.right+1)fail("tick "+text.textContent);
                            }
                            for(const line of $(id).querySelectorAll("polyline")){
                                if(line.points.length!==834||/NaN|Infinity/.test(line.getAttribute("points")))
                                    fail("curve");
                            }
                        }
                        if(tab==="model"&&(m==="shape"&&s!=="window"||m==="raw"&&s==="window")){
                            const ref=s==="window"?rows.prediction.find(a=>a.field===k).relative_all:
                                rows.shape.find(a=>a.field===k&&a.case===s).rms_over_span;
                            const actual=parseFloat($("stats").querySelector("dd").textContent);
                            if(Math.abs(ref*100-actual)>.00051)fail("RMS "+ref+"/"+actual);
                        }
                    }
                    count++;
                }
            }
        }
    }
    return count;
}
"""


def inspect(file, chrome):
    errors, reached, downloads = [], 0, 0
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(offline=True, accept_downloads=True)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(file.resolve().as_uri())
        for width in (320, 390, 540, 768, 911, 1100, 1440):
            page.set_viewport_size({"width": width, "height": 910})
            page.emulate_media(color_scheme="dark" if width % 3 else "light")
            count = page.evaluate(VERIFY)
            check(count == 6+28*4*2+2*2*4, (width, count))
            reached += count
            for tab in ("figure", "model", "ks"):
                page.locator('[data-tab="'+tab+'"]').click()
                if tab != "ks":
                    sample = page.locator("#sample")
                    sample.press("End")
                    check(sample.input_value() == "833", "last point")
                    sample.press("Home")
                    check(sample.input_value() == "0", "first point")
                with page.expect_download() as expected:
                    page.locator("#download").click()
                item = expected.value
                check(item.suggested_filename.startswith("EON-energy-"), "filename")
                with item.path().open(encoding="utf-8-sig", newline="") as stream:
                    rows = list(csv.reader(stream))
                if tab == "ks":
                    check(len(rows) == 10 and rows[1][0] == "ks_full", "KS export")
                else:
                    check(len(rows) == 835 and all(math.isclose(float(y)-float(x), float(z),
                          abs_tol=1.e-14) for *_, x, y, z, unit in rows[1:]), "curve export")
                downloads += 1
        browser.close()
    check(not errors, errors[:5])
    print(reached, "states,", downloads, "exports, no network required")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--chrome", default=os.environ.get("EON_CHROMIUM"))
    args = parser.parse_args()
    inspect(args.file, args.chrome)
