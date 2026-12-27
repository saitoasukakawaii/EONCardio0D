"""Check the numeric evidence without any scientific Python dependencies."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from rounding import analyze
from simulate import CASES,LEVELS,MATRIX
from sources import paper,source,summarize
from spec import (BEAT_KEYS,COLUMNS,DRIFT,FLOW,GRID,HERE,JULIA_SHA,LIMIT,LOSSES,
                  NAMES,PAPER_SHA,PRESSURE,PRINTED,ROUND,TARGET,VOLUME,ZIP_SHA,
                  loss,require,within_printed)


def close(x,y,tol=1e-11):
    require(abs(x-y)<=tol,f"{x} vs {y}, tolerance {tol}")


def rows(path):
    with path.open(newline="",encoding="ascii") as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames and len(set(reader.fieldnames))==len(reader.fieldnames),
                f"invalid columns in {path}")
        result = []
        for row in reader:
            for k,v in row.items():
                if k in ("mode","channel"):
                    continue
                x = float(v)
                require(math.isfinite(x),f"invalid {k} in {path}")
                row[k] = int(x) if x.is_integer() else x
            result.append(row)
    require(result,f"empty file {path}")
    return result


def index(records,keys,expected):
    lookup = {tuple(row[k] for k in keys):row for row in records}
    require(len(records)==len(lookup) and set(lookup)==set(expected),"missing or duplicate "+str(keys))
    return lookup


def provenance(root,archive=None,xml=None):
    info = json.loads((root/"source.json").read_text(encoding="utf8"))
    require((info["paper_sha"],info["zip_sha"],info["julia_sha"])==
            (PAPER_SHA,ZIP_SHA,JULIA_SHA),"source hashes")
    groups = info["groups"]
    require(len(groups)==3,"calibration sets")
    for i,g in enumerate(groups):
        a = g["amplitude"]
        require(len(a)==3 and all(abs(x-y)<=ROUND for x,y in zip(a,PRINTED[i])),
                "Table 5 amplitudes")
        close(loss(PRINTED[i]),g["printed_loss"])
        close(loss(a),g["csv_magnitude_loss"])
        close(loss(a+list(PRINTED[i][3:])),g["table_time_loss"])
        close(loss(a+g["center_s"],(*TARGET[:3],505,505)),g["center_loss"])
        close(within_printed(PRINTED[i][:3]),g["minimum_rounded_loss"])
        require(g["index"]==([3,3,3],[9,2,9],[9,3,9])[i],"peak indices")
        require(g["center_s"]==[235+30*g["index"][j] for j in (0,2)],"peak centers")
        if i:
            close(g["objective"],LOSSES[i],5e-9)
            require(g["count"]==(69 if i==1 else 31) and
                    g["objective"]<g["minimum_rounded_loss"]<=g["csv_magnitude_loss"],
                    "objective discrepancy")
        else:
            require(g["file_times"]==[325,325] and
                    g["printed_loss"]<g["center_loss"]<LOSSES[i],"baseline timing")
    errors = [g["relative_errors"] for g in groups]
    if xml:
        require(paper(xml)==errors,"different paper")
    series = None
    if archive:
        series,counts,times = source(archive)
        actual = json.loads(json.dumps(summarize(series,counts,times,errors)))["groups"]
        for stored,observed in zip(groups,actual):
            require(stored.keys()==observed.keys(),"archive summary fields")
            for key,value in observed.items():
                if key.endswith("_loss"):
                    close(stored[key],value,1e-15)
                else:
                    require(stored[key]==value,"archive summary mismatch at "+key)
    return groups,series


def heartbeat(b,number):
    require(len(b)==number and tuple(b[0])==BEAT_KEYS,"beat archive")
    last,lv = 0,70.
    for r in b:
        close(r["t_s"],last,2e-10)
        close(r["lv0_ml"],lv,2e-10)
        last,lv = r["t_s"]+r["period_s"],r["lv1_ml"]
        require(.05<r["period_s"]<10 and r["wrap"] in (0,1) and
                r["ao_min"]<=r["ao_mean"]<=r["ao_max"] and
                r["lv_min"]<=r["lv0_ml"]<=r["lv_max"] and
                r["lv_min"]<=r["lv1_ml"]<=r["lv_max"],"beat extrema")
        for v in ("av","mv"):
            b1,b2 = r[v+"_back_ml"],r[v+"_drain_back_ml"]
            f1,f2 = b1+r[v+"_ml"],b2+r[v+"_drain_ml"]
            require(-1e-8<=b2<=b1+1e-8 and -1e-8<=f2<=f1+1e-8,"valve transfer")
        delta = lv-r["lv0_ml"]
        close(r["mv_ml"]-r["av_ml"],delta,1e-8)
        close(r["lv_max"]-r["lv_min"],r["av_drain_ml"]-r["mv_drain_ml"]+r["wrap"]*delta,1e-8)
    return last


def simulations(root):
    trials = rows(root/"runs.csv")
    experiments = index(trials,("mode","setting","hz","strict"),MATRIX)
    for row in trials:
        require(0<=row["max_drift_ml"]<=DRIFT and
                0<=row["lv_error"]<=DRIFT and 0<=row["span_error"]<=DRIFT,"conservation")
        require(0<=row["max_window"]<=GRID and row["grid_pass"]==1,"step comparison")
        require(row["cap"]==(.4 if row["strict"] else 1.6) and
                row["limit_ml"]==(1000 if row["mode"] in ("slope6","eq6") else 500) and
                0<row["upper_peak_ml"]<row["limit_ml"] and
                0<row["lower_peak_ml"]<row["limit_ml"],"wall domain")
        require(row["n40"]==36923 and row["n80"]==73846 and
                0<=row["valve_splits"]<=row["splits"] and 0<=row["max_depth"]<=20 and
                (row["mode"]=="crossings")==bool(row["valve_splits"]) and
                (row["mode"]=="eq10")==bool(row["splits"]-row["valve_splits"]),
                "subdivision and sampling")
    pulses = []
    for i in range(3):
        b = rows(root/f"beats-{i}.csv")
        row = experiments["source",i,8000,False]
        close(heartbeat(b,row["beats"]),row["last_start_s"],2e-10)
        require(sum(x["wrap"] for x in b)==row["wrapped"],"wrapped cycles")
        pulses.append(b)
    return trials,pulses


def outcomes(root,archive):
    base = [*CASES,"sample80","following","beat","net","DOP853"]
    groups = [(i,m,c) for i in range(3) for m in base+(["seed"] if not i else []) for c in NAMES]
    vals = rows(root/"windows.csv")+rows(root/"pressure_windows.csv")
    stats = rows(root/"comparison.csv")+rows(root/"pressure_scores.csv")
    keys = ("setting","mode","channel")
    lines = index(vals,keys+("window",),(g+(k,) for g in groups for k in range(16)))
    check = index(stats,keys,groups)
    for group,r in check.items():
        i,m,c = group
        j = NAMES.index(c)
        wave = [lines[group+(k,)] for k in range(16)]
        y = [u["relative"] for u in wave]
        require(all(220+30*k<=u["time_s"]<=220+30*k+32 and
                    u["n"]>=1 and u["relative"]>0 for k,u in enumerate(wave)),"window times")
        amplitude = (min if j else max)(y)
        k = y.index(amplitude)
        close(r["amplitude"],amplitude)
        require(k==r["peak"],"extremum window")
        close(r["time_s"],wave[k]["time_s"])
        error = amplitude-PRINTED[i][j]
        close(error,r["table_error"])
        require(r["engineering"]==(abs(error)<=LIMIT) and
                r["printed"]==(abs(error)<=ROUND),"amplitude comparison")
        require(0<=r["passed"]<=15 and 0<=r["worst"]<15 and
                abs(r["bias"])<=r["rmse"]+1e-12 and
                r["rmse"]<=r["max_error"]+1e-12 and
                (r["passed"]==15)==(r["max_error"]<=LIMIT),"series comparison")
        if archive is not None:
            d = [a-b for a,b in zip(y[:15],archive[i][j])]
            close(max(map(abs,d)),r["max_error"])
            close(abs(d[r["worst"]]),r["max_error"])
            close(math.sqrt(sum(x*x for x in d)/len(d)),r["rmse"])
            close(sum(d)/len(d),r["bias"])
            require(sum(abs(x)<=LIMIT for x in d)==r["passed"],"window score")
    expected = dict(source=(134,9),eq10=(120,7),eq6=(36,0),slope6=(36,0),
                    rounded=(134,9),crossings=(134,9),seed=(45,3),sample80=(134,9),
                    following=(134,9),beat=(134,9),net=(113,6),DOP853=(134,9))
    for name,pair in expected.items():
        group = [s for s in stats if s["mode"]==name]
        require(tuple(sum(s[k] for s in group) for k in ("passed","engineering"))==pair and
                not any(s["printed"] for s in group),name+" retained comparison")
    for mode in ("source","DOP853"):
        miss = check[2,mode,"SV"]
        require(miss["worst"]==2 and miss["passed"]==14,"retained window miss")
    phase = rows(root/"origins.csv")
    index(phase,("setting","index"),((i,j) for i in range(3) for j in range(20)))
    for i,count in enumerate((14,4,0)):
        require(sum(r["SV_passed"]==15 for r in phase if r["setting"]==i)==count,
                "time origin sensitivity")
    return vals,stats,phase

def controls(root):
    short = rows(root/"short.csv")
    cases = [(i,mode,hz) for i in range(3) for mode in ("source","crossings")
             for hz in (*LEVELS,16000)]
    index(short,("setting","mode","hz"),cases+[(i,"Radau",0) for i in range(3)])
    for s in short:
        over = (s["mode"]=="source" and s["hz"]==2000 and s["setting"]!=1)
        require(0<=s["pressure"]<=PRESSURE and 0<=s["volume"]<=VOLUME and
                s["p_over"]==s["v_over"]==0 and 0<=s["flow"] and
                (s["flow"]>FLOW)==over and s["q_over"]==int(over),"probe comparisons")
        close(abs(s["q_measured"]-s["q_reference"]),s["flow"])
        if over:
            require(s["q_id"]==0 and s["q_time_s"]==(6.485 if s["setting"]==0 else 9.725),
                    "retained valve failure")
    long = rows(root/"long.csv")
    index(long,("setting","mode","hz"),[c for c in cases if c[2]!=16000])
    for s in long:
        require(0<=s["ref_drift"]<=DRIFT and s["steps"]>0 and s["nfev"]>s["steps"] and
                0<=s["same_beat_hr"]<=s["hr"] and 0<=s["clock_crossings"]<36923 and
                s["start_s"]>=abs(s["last_s"]) and s["window"]>=0,"pressure reference")
    return short,long


def points(root):
    refs = rows(root/"checkpoints.csv")
    require(list(refs[0])[2:]==COLUMNS.split(","),"pressure reference columns")
    result = {i:{} for i in range(3)}
    for pt in refs:
        i,k = pt["setting"],pt["i"]
        require(k not in result[i] and k/200==pt["t_s"] and 0<=k<=2000,"checkpoint index")
        result[i][k] = pt
        total = sum(pt[f"v{j}"] for j in range(11))+pt["lower_tone"]+pt["upper_tone"]
        close(total,1294.8859259259259,DRIFT)
    for i,subset in result.items():
        require(set(range(0,2001,64))|{40,166,400,1000,1297,1945,2000}<=set(subset),
                "checkpoint coverage")
    return result


def native(exe,refs):
    for i in range(3):
        for name,hz in (("source",2000),("source",8000),("crossings",2000)):
            content = subprocess.check_output([exe,"probe",name,str(i),str(hz)],text=True)
            reader = csv.DictReader(io.StringIO(content))
            require(reader.fieldnames==COLUMNS.split(","),"probe fields")
            results = list(reader)
            require(len(results)==2001,"incomplete native probe")
            over = []
            for j,entry in enumerate(results):
                data = {k:float(v) for k,v in entry.items()}
                require(all(map(math.isfinite,data.values())) and data["t_s"]==j/200,
                        "probe time or finite check")
                total = sum(data[f"v{k}"] for k in range(11))+data["upper_tone"]+data["lower_tone"]
                close(total,1294.8859259259259,DRIFT)
                if j not in refs[i]:
                    continue
                ref = refs[i][j]
                for key,v in data.items():
                    d = abs(v-ref[key])
                    if key.startswith("q"):
                        if d>FLOW:
                            over.append((j,key))
                        require(d<.5,"instantaneous flow regression")
                    elif key[:1] in ("p","v") and key[1:].isdigit():
                        close(v,ref[key],PRESSURE if key[0]=="p" else VOLUME)
                    elif key=="beat":
                        close(v,ref[key],0)
                    elif key in ("start_s","period_s"):
                        close(v,ref[key],1e-5)
                    else:
                        close(v,ref[key],.01)
            expected = []
            if name=="source" and hz==2000 and i!=1:
                expected = [((1297 if i==0 else 1945),"q0")]
            require(over==expected,"unexpected opening-flow discrepancies")
    with TemporaryDirectory() as folder:
        for opts in ([],["probe","source","0","2000x"],["probe","other","0","2000"],
                     ["probe","source","3","2000"],["probe","seed","2","8000"],
                     ["run","source","0","2000"],["run","eq6","1","2000",folder],
                     ["run","source","0","4000",folder,"oops"]):
            done = subprocess.run([exe,*opts],capture_output=True,text=True)
            require(done.returncode==1 and not done.stdout and "eon-tlalka2026:" in done.stderr
                    and not list(Path(folder).iterdir()),"invalid input or output overwrite")


def check(root,exe=None,archive=None,xml=None):
    groups,originals = provenance(root,archive,xml)
    trials,pulses = simulations(root)
    vals,stats,phase = outcomes(root,originals)
    short,long = controls(root)
    refs = points(root)
    if exe:
        native(exe.resolve(),refs)
    for r in trials+long:
        if "ref_drift" in r:
            mode = "DOP853"
        elif r["hz"]==8000 and not r["strict"]:
            mode = r["mode"]
        else:
            continue
        setting = r["setting"]
        selected = {x["channel"]:x for x in stats if x["setting"]==setting and x["mode"]==mode}
        amplitudes = [selected[n]["amplitude"] for n in NAMES]
        times = [selected[n]["time_s"] for n in ("HR","SV")]
        close(r["objective"],loss(amplitudes+times,(*TARGET[:3],505,505)))
    waves = {(r["setting"],r["mode"],r["channel"],r["window"]):r["relative"] for r in vals}
    for r in long:
        if r["hz"]==8000:
            i = r["setting"]
            error = max(abs(waves[i,r["mode"],c,k]-waves[i,"DOP853",c,k])
                        for c in NAMES for k in range(16))
            close(r["window"],error)
    print("Tlalka | 100 calibration records, 48 trajectories, 3 independent 700 s pressure runs")
    print("Source law | 134/135 windows, 9/9 amplitude engineering, 0/9 printed precision")
    print("Retained | setting 2 SV window 3 and two coarse valve-opening flow misses")
    return dict(groups=groups,intervals=analyze(groups),trials=trials,pulses=pulses,windows=vals,stats=stats,
                phase=phase,short=short,long=long)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence",type=Path,nargs="?",default=HERE/"evidence")
    p.add_argument("--exe",type=Path)
    p.add_argument("--archive",type=Path)
    p.add_argument("--xml",type=Path)
    args = p.parse_args()
    check(args.evidence,args.exe,args.archive,args.xml)
