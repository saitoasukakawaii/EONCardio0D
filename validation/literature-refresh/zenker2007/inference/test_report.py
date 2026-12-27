"""Optional browser regression for the stand-alone inference comparison."""
import argparse
import csv
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from design import require

STATES = """
() => {
 let n=0;
 for(const p of ["normal","uniform"])for(const sd of [10,30]){
  for(const stage of ["prior","before","30","40","50","60","70"]){
   get("prior").value=p;get("sigma").value=sd;get("observation").value=stage;
   configure();
   if (get("maps").hidden!==!shown.includes(stage)||selected.observation!==stage||
       selected.prior!==p||selected.sd!==sd||/NaN|undefined|Infinity/.test(document.body.innerText)||
       document.documentElement.scrollWidth>innerWidth||
       document.querySelectorAll("#posterior tbody tr").length!==7||
       document.querySelectorAll("#posterior button[aria-pressed=true]").length!==1)
       throw Error([p,sd,stage]);
   if(label){
     if(!get("smooth").textContent.includes("符合"))throw Error(label);
     const fail=label==="5A3"||label==="6B3";
     if(get("raw").textContent.includes("超限")!==fail)throw Error("Outcome "+label);
     for (const name of names) {
       const cv=get(name),g=cv.getContext("2d");
       if(!g.getImageData(Math.floor(cv.width/2),Math.floor(cv.height/2),1,1).data[3])throw Error(name);
     }
   }
   n++;
  }
 }
 return n;
}
"""


def check(browser,path,width,shots):
    page = browser.new_page(viewport={"width":width,"height":920},
                            color_scheme="dark" if width in (900,390) else "light")
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.set_default_timeout(6000)
    page.goto(path.resolve().as_uri())
    require(not errors and "6B3" in page.inner_text("#figure"),errors)
    if shots:
        page.screenshot(path=shots/f"inv-{width}.png",full_page=True)
    page.click("#case5")
    page.click("#focus")
    require(page.get_attribute("#col","max")=="7" and "5A3" in page.inner_text("#figure"),"Zoom")
    page.locator("#col").press("End")
    require(page.input_value("#col")=="7","Zoom navigation")
    if shots:
        page.screenshot(path=shots/f"inv-{width}-zoom.png",full_page=True)
    page.click("#case6")
    require(page.get_attribute("#col","max")=="49","Restore")
    require("6B3" in page.inner_text("#figure") and "23.48%" in page.inner_text("#info"),"Case 6")
    current = page.inner_text("#cell")
    page.click("#target",position={"x":100,"y":80})
    require(page.inner_text("#cell")!=current,"Cell selection")
    page.locator("#row").press("End")
    require(page.input_value("#row")=="49","Keyboard control")
    page.click("#locate")
    require(page.inner_text("#cell")==current,"Maximum error selection")
    for node in page.locator("summary").all():
        node.click()
    require(page.evaluate("document.documentElement.scrollWidth")<=width,"Expanded layout")
    if shots:
        page.screenshot(path=shots/f"inv-{width}-expanded.png",full_page=True)
    for name,expected in (("cells",2500),("export",28)):
        with page.expect_download() as file:
            page.click("#"+name)
        with file.value.path().open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        require(len(rows)==expected,"Exported rows")
        if name=="cells":
            require(rows[0]["reading"]==str(page.evaluate("D.target[label][0][0]")),"Export data")
    page.click("button[data-obs='50']")
    require(not page.is_visible("#maps"),"Unpublished condition")
    require(page.evaluate(STATES)==28 and not errors,errors)
    page.close()
    print(width,"28 checked")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("--screenshots",type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("EON_CHROMIUM"))
        try:
            for width in (1440,900,702,390,320):
                check(browser,args.report,width,args.screenshots)
        finally:
            browser.close()
