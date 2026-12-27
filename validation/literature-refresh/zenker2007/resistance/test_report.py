"""Optional headless regression of the offline Figure 7 comparison."""
import argparse
import csv
import os
from pathlib import Path

from playwright.sync_api import sync_playwright
from trial import require


STATES = """
() => {
 let n=0;
 function checkState(){
  const canvases=[...document.querySelectorAll("canvas")].filter(c=>c.clientWidth>0);
  if (!canvases.length && !(pane==="families" && val("witness")==="30"))throw Error(pane);
  for(const c of canvases){
   const px=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
   let ink=0;for(let k=3;k<px.length;k+=44)ink+=px[k]>0;
   if(ink<20)throw Error("Missing drawing "+c.id);
  }
  if(/NaN|undefined|Infinity/.test(document.body.innerText) ||
    document.documentElement.scrollWidth>innerWidth || document.querySelectorAll("nav button[aria-pressed=true]").length!==1)
   throw Error([innerWidth,pane,val("panel"),val("prior"),val("method"),val("layer")]);
  n++;
 }
 openPane("figure");
 for(const p of ["archive","paper"])for(const m of ["local","direct"])for(const k of "ABC"){
  get("prior").value=p;get("method").value=m;get("panel").value=k;
  loadFigure();
  const pass=p==="archive"&&(m==="local"||k==="C");
  if(get("status").textContent.includes("符合")!==pass || !display.length ||
     get("transfer").tBodies[0].rows.length!==scenario.score.components.length+1)
     throw Error("Classification or components");
  for(const layer of ["both","source","model"]){
   get("layer").value=layer;get("layer").onchange();
   if(get("angle").disabled!==(layer==="source"))throw Error("Source orientation");
   checkState();
  }
  get("angle").value=65;drawFigure();pickPoint(display.length-1);
  if(!get("legendRef").hidden||selected!==display.length-1)throw Error("Projection");
  checkState();
  get("restore").click();
 }
 openPane("integrate");
 for(const k of D.obs){
   get("stage").value=k;drawMargins();
   if(document.querySelectorAll("#curves tbody tr").length!==6)throw Error("Marginals");
   checkState();
 }
 openPane("families");
 for(const k of [30,40,50,60,70]){
   get("witness").value=k;drawFits();
   if(get("flows").hidden!==(k===30)||get("familyTable").querySelectorAll("tbody tr").length!==(k===30?1:4))
      throw Error("Families");
   checkState();
 }
 return n;
}
"""


def check(browser,path,width,shots):
    page = browser.new_page(viewport={"width":width,"height":960},
                            color_scheme="dark" if width in (900,390) else "light")
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.set_default_timeout(7000)
    page.goto(path.resolve().as_uri())
    require(not errors and "7B" in page.inner_text("#headline"),errors)

    def shot(name):
        if shots:
            page.screenshot(path=shots/f"{name}-{width}.png",full_page=True)

    def download(key,expected):
        with page.expect_download() as result:
            page.click("#"+key)
        with result.value.path().open(encoding="utf8",newline="") as f:
            data = list(csv.DictReader(f))
        require(len(data)==expected,"Export length")
        return data
    shot("display")
    page.select_option("#panel","A")
    page.locator("#angle").press("ArrowRight")
    require(page.input_value("#angle")=="5" and not page.is_visible("#legendRef"),"Rotate cloud")
    page.locator("#rank").press("End")
    require(page.input_value("#rank")=="378","Rank selection")
    page.click("#restore")
    require(page.input_value("#angle")=="0" and page.is_visible("#legendRef"),"Reset angle")
    xy = page.evaluate("()=>[display[5].x,display[5].y]")
    page.locator("#plot").click(position=dict(x=xy[0],y=xy[1]))
    require(page.input_value("#rank")=="6","Nearest point")
    page.select_option("#prior","paper")
    require("超限" in page.inner_text("#status"),"Prior switch")
    shot("prior")
    points = download("exportCloud",1037)
    require(sum(x["visible"]=="0" for x in points)==2,"Offscreen classification")
    page.click("#inspect")
    require(page.input_value("#stage")=="30" and page.is_visible("#curves"),"Linked observation")
    shot("margin")
    rows = download("exportMargin",345)
    for key in ("archive_mass","paper_mass"):
        require(abs(sum(float(x[key]) for x in rows if x["axis"]=="T")-1)<1e-12,"Mass export")
    page.click('button[data-pane="families"]')
    shot("family")
    require({float(r["r"]) for r in download("exportFits",4)}=={.1,.3,1.,2.},"Witness export")
    require(page.evaluate(STATES)==60 and not errors,errors)
    page.close()
    print(width,"60 checked",flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--screenshots",type=Path)
    args = p.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("EON_CHROMIUM"))
        try:
            for width in (1440,900,702,390,320):
                check(browser,args.report,width,args.screenshots)
        finally:
            browser.close()
