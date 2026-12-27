"""Optional Chromium regression of the two offline Tlalka report modes."""
import argparse
import csv
import os
from pathlib import Path

from playwright.sync_api import sync_playwright
from spec import require

STATES = """
() => {
 let n=0;
 const check=()=>{
   if(/NaN|undefined|Infinity/.test(document.body.innerText) ||
      document.querySelectorAll('nav [aria-pressed=true]').length!==1 ||
      document.documentElement.scrollWidth>innerWidth)
      throw Error([pane,method(),setting(),innerWidth]);
   const tables=[...document.querySelectorAll('table')].filter(t=>t.clientWidth);
   if(!tables.length || tables.some(t=>t.scrollWidth>t.parentElement.clientWidth+1))throw Error('table');
   for(const c of document.querySelectorAll("canvas")){
      if(!c.clientWidth)continue;
      const buf=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
      let ink=0;
      for(let j=3;j<buf.length;j+=68)ink+=buf[j]>0;
      if(ink<100)throw Error('empty plot');
   }
   n++;
 };
 for(let id=0;id<3;id++){
   get('setting').value=id;
   openPane('wave');
   const opts=[...get('method').options].map(x=>x.value);
   if(opts.length!==(id===0?12:11) || opts.includes('seed')!==(id===0))throw Error('choices');
   for(const variant of opts){
      get('method').value=variant;
      get('method').onchange();
      if(method()!==variant || curveRows.some(row=>row.length!==16))throw Error('load');
      get('worst').click();
      if(D.reference && (get('windowStatus').classList.contains('alert')!==
          channelRows.some(x=>x.passed<15)))throw Error('worst case');
      check();
      get('window').value=16;
      renderWave();
      if(get('windowStatus').textContent!=='无参照')throw Error('missing final record');
      check();
   }
   openPane('beat');
   for(const t of [0,220,500,620,700]){
      chooseBeat(t,true);
      if(currentData.length!==[653,811,812][id])throw Error('beat count');
      check();
   }
   const wrap=currentData.find(b=>b.wrap);
   chooseBeat(wrap.t_s);
   if(!get('explain').innerText.includes("拍界修正 "))throw Error('wrapped extrema');
   check();
 }
 openPane('verify');check();
 openPane('loss');check();
 openPane('plate');
 if(get('sequence').options.length!==(D.reference?3:2))throw Error("resolution");
 for(const fig of get('figure').options){
   get('figure').value=fig.value;
   for(const choice of get('sequence').options){
     get('sequence').value=choice.value;
     renderPlate();
     for(const pos of [0,14]){
       get('plateIndex').value=pos;renderPlate();check();
     }
     get('plateWorst').click();
     const {score}=plateSelection();
     if(+get("plateIndex").value!==score.worst_window ||
        !get("plateTotals").innerText.includes(score.passed+" / "+score.n))throw Error("plate score");
     check();
   }
 }
 openPane("pv");
 for(const at of [220,500]){
   get("pvAnchor").value=at;get("pvAnchor").onchange();
   for(const ink of ["green","purple"]){
     get("pvInk").value=ink;
     for(const both of [true,false]){
       get("otherInk").checked=both;
       for(const zoom of [true,false]){
         get("pvZoom").checked=zoom;
         renderLoop();
         if(get("pvFlag").classList.contains("alert")===(at===500&&ink==="green"))
           throw Error("PV result");
         check();
       }
     }
   }
 }
 return n;
}
"""


def check(browser,path,width,shots):
    page = browser.new_page(viewport={"width":width,"height":980},
                            color_scheme="dark" if width in (900,390) else "light")
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror",lambda err:errors.append(str(err)))
    page.goto(path.resolve().as_uri())
    require(not errors and "134 / 135" in page.inner_text("#passes"),errors)
    overlay = page.evaluate("()=>!!D.reference")
    tag = "full" if overlay else "compact"

    def shot(name):
        if shots:
            page.screenshot(path=shots/f"{tag}-{name}-{width}.png",full_page=True)

    def download(key,count):
        with page.expect_download() as result:
            page.click("#"+key)
        with result.value.path().open(newline="",encoding="utf8") as f:
            data = list(csv.DictReader(f))
        require(len(data)==count,"CSV length")
        return data

    shot("response")
    if overlay:
        require("1 项超限" in page.inner_text("#windowStatus") and
                "-0.0245" in page.inner_text("#windowData"),"window mismatch")
    page.locator("#window").press("End")
    require(page.input_value("#window")=="16" and "无参照" in page.inner_text("#windowStatus"),
            "last window")
    page.locator("#response").click(position={"x":55,"y":55})
    require(int(page.input_value("#window"))<5,"select window")
    page.click("#worst")
    require(page.input_value("#window")=="3","locate discrepancy")
    raw = download("waveCsv",48)
    require(abs(float(raw[34]["relative"])-.71675334)<1e-6,"window export")
    page.click("#jump")
    require(page.is_visible("#pulse") and 295<=page.evaluate("()=>selectedTime")<=298,"linked beat")
    page.select_option("#setting","0")
    page.click("#rest")
    require("92.725" in page.inner_text("#volumes") and "76.097" in page.inner_text("#volumes"),
            "resting volume definitions")
    shot("beat")
    page.locator("#pulse").press("Home")
    require(page.input_value("#pulse")=="1","keyboard selection")
    page.locator("#circulation").click(position={"x":65,"y":80})
    require(int(page.input_value("#pulse"))>1,"beat selection")
    require(float(download("beatCsv",653)[0]["t_s"])==0,"beat export")
    page.click('button[data-page="verify"]')
    shot("checks")
    download("screenCsv",102)
    page.click('button[data-page="loss"]')
    shot("loss")
    page.click('button[data-page="plate"]')
    require("38 / 42" in page.inner_text("#plateTotals") and
            "1.4247" in page.inner_text("#readings"),"Figure 7 release")
    shot("ratio")
    ratios = download("plateCsv",42)
    require(ratios[3]["experimental"]=="" and ratios[3]["plotted"]!="","hidden points")
    page.select_option("#figure","6")
    page.locator("#plateChart").click(position={"x":45,"y":90})
    page.click("#plateWorst")
    require(page.input_value("#plateIndex")=="2" and "0.7413" in page.inner_text("#readings"),
            "Figure 6 locator")
    page.click("#plateJump")
    require(page.input_value("#setting")=="2" and page.input_value("#window")=="3",
            "link to absolute window")
    page.click('button[data-page="pv"]')
    shot("loop")
    require("84.88%" in page.inner_text("#pvCoverage") and "第 205 拍" in page.inner_text("#pvBeat"),
            "missing purple arc or beat number")
    page.uncheck("#pvDash")
    require(page.evaluate('get("modelKey").style.borderTopStyle')=="solid","solid line")
    page.check("#pvZoom")
    page.uncheck("#otherInk")
    page.locator("#pvChart").click(position={"x":95,"y":180})
    shot("lower")
    page.select_option("#pvAnchor","500")
    page.click("#pvLow")
    require("37.91" in page.inner_text("#pvReading"),"low volume")
    page.click("#pvHigh")
    require("119.62" in page.inner_text("#pvReading") and "第 471 拍" in page.inner_text("#pvBeat"),
            "high volume")
    count = page.evaluate("()=>loopTrace().length")
    sample = download("pvCsv",count)
    require(float(sample[0]["phase"])==0 and float(sample[-1]["phase"])==1,"trace endpoints")
    page.click("#pvJump")
    require(page.input_value("#pulse")=="471" and page.input_value("#setting")=="0","linked beat")
    n = 149 if overlay else 134
    require(page.evaluate(STATES)==n and not errors,errors)
    page.close()
    print(tag,width,n,"checked",flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path,nargs="+")
    p.add_argument("--screenshots",type=Path)
    args = p.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("EON_CHROMIUM"))
        try:
            for path in args.report:
                for width in (1440,900,702,390,320):
                    check(browser,path,width,args.screenshots)
        finally:
            browser.close()
