"""Optional browser checks for the self-contained local comparison."""
import argparse
import csv
import os
from pathlib import Path

from playwright.sync_api import sync_playwright
from spec import require

SWEEP = """
() => {
  let count=0;
  for (const p of ['text_s1','table']) {
    id('preset').value=p;
    for (const [v,n] of [['4',29],['3',23],['8',15],['9',10],['eq',51]]) {
      view=v;
      for (const k of Object.keys(variables).slice(0,v==='eq'?5:v==='4'?4:1)) {
        id('channel').value=k;
        for (const s of data.series.slice(0,v==='3'||v==='eq'?6:1)) {
          id('log').value=s;
          configure();
          if(chart.points.length!==n||document.querySelectorAll('tbody tr').length!==n||
            /NaN|Infinity|undefined/.test(id('plot').innerHTML)||
            document.documentElement.scrollWidth>innerWidth||
            Math.abs(chart.points[active][3])!==Math.max(...chart.points.map(a=>Math.abs(a[3]))))
            throw new Error([v,k,s,p]);
          select(n-1);
          if(Number(id('cursor').value)!==n-1)throw new Error('Range mismatch');
          count++;
        }
      }
    }
  }
  return count;
}
"""


def verify(browser,path,width,dark,shots):
    page = browser.new_page(viewport={"width":width,"height":900},color_scheme="dark" if dark else "light")
    errors = []
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.set_default_timeout(5000)
    page.goto(path.resolve().as_uri())
    require(not errors and page.inner_text("#coverage").startswith("29 / 29"),errors)
    def screenshot(name):
        if shots:
            page.screenshot(path=shots/f"zen-{width}-{name}.png",full_page=True)
    screenshot("initial")
    page.select_option("#channel","HR_bpm")
    require("1400" in page.inner_text("#stats"), "Peak time")
    page.locator("#cursor").press("Home")
    require(page.input_value("#cursor")=="0", "Keyboard navigation")
    page.click("#peak")
    require("1400" in page.inner_text("#stats"), "Peak navigation")
    page.click("button[data-view='9']")
    page.select_option("#preset","table")
    require(page.inner_text("#coverage").startswith("8 / 10") and page.is_visible(".warning"),"Failures")
    screenshot("fit")
    page.click("summary")
    require(page.evaluate("document.documentElement.scrollWidth")<=width, "Table overflow")
    with page.expect_download() as download:
        page.click("#download")
    with download.value.path().open(encoding="utf8") as f:
        rows = list(csv.reader(f))
    require(len(rows)==11 and float(rows[-1][0])==50 and float(rows[-1][-1])>.64,"Export")
    page.click("summary")
    page.click("button[data-view='3']")
    screenshot("starling")
    page.click("button[data-view='eq']")
    page.select_option("#channel","SV_ml")
    page.locator("#cursor").press("Home")
    require("3000" in page.inner_text("#stats"), "Low-volume branch")
    screenshot("equilibrium")
    require(page.evaluate(SWEEP)==84 and not errors,errors)
    page.close()
    print(width,"dark" if dark else "light","84 views")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("--screenshots",type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(executable_path=os.environ.get("EON_CHROMIUM"))
        try:
            for width in (1440,960,390,320):
                verify(chrome,args.report,width,width in (960,390),args.screenshots)
        finally:
            chrome.close()
