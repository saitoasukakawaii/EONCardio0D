"""Check archived coverage, formulae and residuals offline with the standard library."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import subprocess

from spec import (BREAKS, CONSTANTS, FIG_LIMITS, FIT_TOL, HERE, LEDGER, NAMES, PDF_SHA,
                  POINT_SHA, RESIDUAL, SOURCE_SHA, STEADY, TOLERANCE, readings, require)


def near(a,b,tol=1e-10):
    require(math.isfinite(a) and math.isfinite(b) and abs(a-b)<=tol,(a,b,tol))


def check_figures(path,runs):
    with path.open(encoding="utf8") as f:
        records = list(csv.DictReader(f))
    points = readings()
    require(len(records)==len(points)==279,"Reading coverage")
    for preset,(p0,k,v0) in CONSTANTS.items():
        summary = {fig:dict(samples=0,passed=0,peaks={}) for fig in FIG_LIMITS}
        failures = []
        for r,point in zip(records,points):
            fig,series = r["figure"],r["series"]
            require((fig,series)==(point["figure"],point["series"]),"Reading order")
            x,actual,prediction = (float(r[key]) for key in ("input","reading",preset))
            near(x,float(point["input"]))
            near(actual,float(point["reading"]))
            if fig=="9":
                near(prediction,p0*math.expm1(k*(x-v0)))
            error = prediction-actual
            near(error,float(r["error_table" if preset=="table" else "error_s1"]))
            group = summary[fig]
            group["samples"] += 1
            if abs(error)<=FIG_LIMITS[fig]:
                group["passed"] += 1
            else:
                failures.append((fig,x))
            peaks = group["peaks"]
            peaks[series] = max(abs(error),peaks.get(series,0.))
        require(summary==runs[preset]["figures"],f"{preset} figure totals")
        require(failures==([("9",45.),("9",50.)] if preset=="table" else []),
                f"{preset} changed screening results {failures}")


def measurement(row,preset):
    p0,k,v0 = CONSTANTS[preset]
    if preset=="table":
        cv,low,high = 111.,25.9,103.8
    else:
        cv,low,high = 111.11,34.5/1.33,138./1.33
    require(all(math.isfinite(v) for v in row.values()),"Nonfinite state")
    es,ed,va,vv,s = (row[k] for k in NAMES[:5])
    require(es>=v0 and ed>=v0 and min(va,vv)>=0 and 0<=s<=1,"Invalid state")
    pa,pv = (va-700)/4,(vv-3100+400*s)/cv
    rate,resistance = (40+140*s)/60,1.067*(.5+1.5*s)
    work = 10**row["logc"]*(low*(1-s)+high*s)
    afterload = pa-p0*math.expm1(k*(ed-v0))
    next_es = max(v0,ed-work*(ed-v0)/afterload) if afterload>0 else v0
    next_ed = es
    if pv>p0*math.expm1(k*(es-v0)):
        gap = pv-p0*math.expm1(k*(es-v0))
        next_ed -= math.log1p(gap*math.expm1(-k*(p0+pv)*(1/rate-4/15)/.0025)/(p0+pv))/k
    for key,val in zip(NAMES[5:],(pa,pv,rate*60,rate*(ed-es),ed-es,next_ed-next_es,(pa-pv)/resistance)):
        near(row[key],val)
    near(va+vv,row["initial_ml"]+row["external_ml"],LEDGER)
    near(row["refill_ml"],0.)
    require(0<=row["max_residual_ml"]<=LEDGER,"Inventory residual")
    return rate*(next_es-es),rate*(next_ed-ed)


def check_roots(path,stats,preset):
    with path.open(encoding="utf8") as f:
        rows = [{k:float(v) for k,v in item.items()} for item in csv.DictReader(f)]
    require(len(rows)==len(STEADY),"Equilibrium count")
    slope,tau = (.1838,20.) if preset=="table" else (4.595119850/25,1/(2*math.pi*.008))
    for x,(total,exponent,feedback) in zip(rows,STEADY):
        require((x["initial_ml"],x["logc"],x["feedback"])==(total,exponent,feedback),
                "Unexpected equilibrium grid")
        near(x["external_ml"],0)
        near(x["time_s"],0)
        near(x["Va_ml"]+x["Vv_ml"],total,RESIDUAL)
        des,ded = measurement(x,preset)
        target = 1/(1+math.exp(slope*(x["Pa_mmHg"]-70))) if feedback else .5
        near(x["S"],target,RESIDUAL)
        residual = max(abs(des),abs(ded),abs(x["CO_ml_s"]-x["cap_ml_s"]),abs(x["S"]-target)/tau)
        near(residual,x["max_rate"],1e-10)
        require(0<=x["max_rate"]<=RESIDUAL and residual<=RESIDUAL, "Unbalanced equilibrium")
        require((abs(x["SV_ml"])<=1e-8)==(total<=3800-400*x["S"]), "Closed-valve branch")
    eq = stats["equilibrium"]
    near(eq["maximum_rate"],max(x["max_rate"] for x in rows),1e-16)
    near(eq["ledger_ml"],max(x["max_residual_ml"] for x in rows),1e-16)
    for group,data in (("fixed",rows[:306]),("closed",rows[306:612])):
        require(eq[group]==dict(samples=306,zero_stroke=sum(abs(x["SV_ml"])<=1e-8 for x in data),
                                negative_pressure=sum(x["Pa_mmHg"]<-1e-9 for x in data),
                                minimum_pressure_mmHg=min(x["Pa_mmHg"] for x in data)),group)
    return rows


def comparison(comp,n):
    require(comp["samples"]==n and set(comp["max_abs"])==set(comp["peak_row"])==set(NAMES),
            "Unexpected numerical coverage")
    for k,limit in TOLERANCE.items():
        require(0<=comp["max_abs"][k]<=limit and isinstance(comp["peak_row"][k],int)
                and 0<=comp["peak_row"][k]<n, k)


def check_run(path,preset,stats):
    for mode,n,rows in (("starling",306,306),("fluid",3601,36001)):
        for steps in (20,40):
            item = stats["rk4"][f"{mode}_{steps}"]
            require(item["rows"]==rows and 0<=item["ledger_ml"]<=LEDGER,"Sampling or drift")
            if steps==40:
                comparison(item["step_change"],n)
            if preset=="text_s1":
                comparison(item["dop853"],n)
                if mode=="fluid":
                    comparison(item["initial_45s"],451)
    roots = check_roots(path,stats,preset)
    eq = stats["equilibrium"]
    comparison(eq["fixed_vs_600s"],306)
    comparison(eq["closed_vs_fluid"],2)
    if preset=="text_s1":
        comparison(eq["fixed_vs_dop853"],306)
        comparison(eq["closed_vs_dop853"],2)

    by_time = {row["time_s"]:row for row in stats["landmarks"]}
    require(len(by_time)==len(stats["landmarks"])==9 and set(BREAKS)<=set(by_time),"Landmark times")
    for t,row in by_time.items():
        measurement(row,preset)
        near(row["initial_ml"],4825)
        near(row["logc"],0.)
        near(row["external_ml"],min(1000,max(t-2000,0))-min(1000,max(t-600,0)),LEDGER)
    for k in NAMES:
        diff = [abs(by_time[t][k]-x[k]) for t,x in zip((600,2000),roots[-2:])]
        near(eq["closed_vs_fluid"]["max_abs"][k],max(diff),1e-15)
        near(by_time[3600][k],by_time[600][k],TOLERANCE[k])


def check_executable(exe,folder):
    for invalid in ((),("equilibrium","text_s1","20"),("starling","table"),
                    ("fluid","text_s1","35"),("fluid","table","40x"),
                    ("fluid","table","0"),("fluid","source","20"),("xxx","text_s1","20")):
        run = subprocess.run([exe,*invalid],capture_output=True)
        require(run.returncode==1 and run.stderr and not run.stdout,invalid)
    for preset in CONSTANTS:
        out = subprocess.check_output([exe,"equilibrium",preset],text=True)
        live = list(csv.DictReader(io.StringIO(out)))
        with (folder/f"{preset}-equilibrium.csv").open(encoding="utf8") as f:
            saved = list(csv.DictReader(f))
        require(len(live)==len(saved)==len(STEADY),"CLI equilibrium sampling")
        for observed,expected in zip(live,saved):
            require(observed.keys()==expected.keys(),"CLI equilibrium fields")
            for k,v in observed.items():
                near(float(v),float(expected[k]),RESIDUAL)


def check(folder):
    report = json.loads((folder/"results.json").read_text(encoding="utf8"))
    require(report["source_sha256"]==SOURCE_SHA and report["readings_sha256"]==POINT_SHA
            and report["pdf_sha256"]==PDF_SHA, "Source digests")
    require(report["tolerance"]==TOLERANCE and report["figure_limits"]==FIG_LIMITS
            and report["steady_limit"]==RESIDUAL and report["ledger_limit_ml"]==LEDGER
            and report["fit_limits"]==FIT_TOL, "Unexpected limits")
    fit = report["fit"]
    require(fit["points"]==18 and tuple(fit["source"])==CONSTANTS["text_s1"]
            and len(fit["fitted"])==3, "Calibration")
    near(fit["sse_mmHg2"],8.372208471,1e-6)
    near(fit["relative"],max(abs(a/b-1) for a,b in zip(fit["fitted"],fit["source"])))
    def p(v,p0,k,v0):
        return p0*math.expm1(k*(v-v0))
    near(fit["pressure_mmHg"],max(abs(p(i/10,*fit["fitted"])-p(i/10,*fit["source"])) for i in range(501)))
    for k,limit in FIT_TOL.items():
        require(0<=fit[k]<=limit,"Refit threshold")
    runs = report["runs"]
    require(set(runs)==set(CONSTANTS),"Preset coverage")
    for preset,stats in runs.items():
        check_run(folder/f"{preset}-equilibrium.csv",preset,stats)
    check_figures(folder/"comparison.csv",runs)
    print("Zenker 2007 | 306 end states, 3601 times, 12 channels, 2 steps, 18 fit points")
    print("Figure readings | Text S1 279/279, rounded 277/279 | balanced states 2 x 614")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path,nargs="?",default=HERE/"evidence")
    parser.add_argument("--exe",type=Path,help="Also check native CSV and argument handling")
    args = parser.parse_args()
    check(args.folder)
    if args.exe:
        check_executable(args.exe.resolve(),args.folder)
