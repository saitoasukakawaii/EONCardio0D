"""Offline consistency checks using the Python standard library."""
import argparse
import csv
import io
import json
from math import fsum,isfinite
from pathlib import Path
import subprocess

from calibration import VOL,PRESS,PV_BOX
from window_checks import CASES,HERE,load_sequences,metrics,readings,require

JOULE = 133.322e-6


def check_keys(rows,columns,expected):
    actual = [tuple(r[k] for k in columns) for r in rows]
    require(len(actual)==len(set(actual)) and set(actual)==set(expected),
            "missing or repeated record for "+", ".join(columns))


def equal(x,y,tol=2e-12):
    if isinstance(x,list):
        require(len(x)==len(y),"list length changed")
        for a,b in zip(x,y):
            equal(a,b,tol)
    elif isinstance(x,dict):
        require(x.keys()==y.keys(),"columns changed")
        for key in x:
            equal(x[key],y[key],tol)
    elif isinstance(x,float):
        require(abs(x-y)<=tol,f"{x} vs {y}")
    else:
        require(x==y,f"{x} vs {y}")


def displayed(path):
    spans = {"purple":[],"green":[]}
    x,y,b,r = PV_BOX
    with path.open(encoding="ascii",newline="") as f:
        for row in csv.DictReader(f):
            ink = row["ink"]
            h,a,z = [int(row[k]) for k in ("y","left","right")]
            require(y<h<b and x<a<=z<r,"contour outside axes")
            current = spans[ink]
            require(not current or (h,a)>(current[-1][0],current[-1][2]),"repeated contour pixels")
            current.append([h,a,z])
    return spans


def samples(reader):
    data = {220:[],500:[]}
    for row in reader:
        seg = [float(row[k]) for k in ("beat","t_s","phase","lv_ml","lv_mmhg",
                                      "av_ml_s","mv_ml_s","av_ml","mv_ml")]
        require(all(map(isfinite,seg)),"non-finite cycle trace")
        data[int(row["anchor_s"])].append(seg)
    return data


def check_cycles(data,scores,hz,preview):
    for key,rows in data.items():
        rec, = [r for r in scores["loops"] if r["anchor"]==key and r["hz"]==hz]
        idx,t,f,v,p,av,mv,cav,cmv = zip(*rows)
        require(set(idx)=={rec["beat"]} and f[0]==0 and f[-1]==1,"wrong beat or phase")
        require(key<=t[0]<key+2 and cav[0]==0 and cmv[0]==0,"wrong anchor or initial transport")
        require(all(a<b for a,b in zip(t,t[1:])),"time order")
        require(all(abs((u-t[0])/rec["period"]-s)<1e-7 for u,s in zip(t,f)),"wrong clock")
        for x,y in [(t[0],rec["start"]),(min(v),rec["v_min"]),(max(v),rec["v_max"]),
                    (min(p),rec["p_min"]),(max(p),rec["p_max"]),(cav[-1],rec["av_ml"]),
                    (cmv[-1],rec["mv_ml"])]:
            equal(float(x),y,2e-6)
        residual = max(abs(w-v[0]-a+q) for w,a,q in zip(v,cmv,cav))
        require(residual<(5e-7 if preview else 1e-8),"loop balance")
        work = -JOULE*fsum((q+s)/2*(b-a) for a,b,q,s in zip(v,v[1:],p,p[1:]))
        equal(work,rec["work_j"],2e-4 if preview else 2e-7)
        if not preview:
            require(len(rows)==rec["n"],"unreported sample count")
            flux = [q*(a-b) for q,a,b in zip(p,av,mv)]
            other = JOULE*fsum((b-a)*(u+w)/2 for a,b,u,w in zip(t,t[1:],flux,flux[1:]))
            equal(other,rec["work_flux_j"],2e-7)


def check(root,exe=None,archive=None,series_root=HERE.parent/"evidence"):
    dots = readings(root/"readings.csv")
    waves = load_sequences(series_root,archive)
    scores = json.loads((root/"scores.json").read_text(encoding="ascii"))
    check_keys(scores["comparison"],("figure","setting","mode"),
               [(n,i,m) for n,i in CASES for m in ("source","archive","DOP853")])
    check_keys(scores["contours"],("anchor","ink"),
               [(t,c) for t in (220,500) for c in ("purple","green")])
    check_keys(scores["pressure"],("anchor",),[(220,),(500,)])
    check_keys(scores["loops"],("anchor","hz"),
               [(t,h) for t in (220,500) for h in (2000,4000,8000,16000)])
    check_keys(scores["color_check"],("figure","cut"),
               [(n,c) for n in (3,6,7) for c in (22,34)])
    check_keys(scores["contour_check"],("anchor","ink","cut"),
               [(t,k,c) for t,k in ((220,"purple"),(500,"green")) for c in (22,34)])
    for entry in scores["color_check"]:
        require(0<=entry["max_change_px"]<=.5,"marker sensitivity")
        changed = [["HR",5,"pink"]] if (entry["figure"],entry["cut"])==(7,34) else []
        equal(entry["changed"],changed)
    for entry in scores["contour_check"]:
        fwd,rev = entry["ink_to_path"],entry["path_to_ink"]
        if entry["ink"]=="green":
            require(.9<=min(fwd,rev)<=max(fwd,rev)<=1,"green sensitivity")
        else:
            require(fwd==1 and .84<=rev<.9,"purple sensitivity")
    for name,series in metrics(dots,waves).items():
        equal(series,[r for r in scores[name] if r.get("mode","source") in waves])
    primary = {(r["figure"],r["mode"]):(r["n"],r["passed"],r["above_band"])
               for r in scores["comparison"] if r["setting"]!=1}
    for mode in ("source","DOP853","archive"):
        equal(primary[3,mode],(44,44,0))
        equal(primary[6,mode],(36,36,0) if mode=="archive" else (36,35,1))
        equal(primary[7,mode],(42,40,0) if mode=="archive" else (42,38,4))
    require(len(scores["adjacent"])==32 and max(abs(r["delta"]) for r in scores["adjacent"])<.0015,
            "cross-plate overlap")
    require([g["n"] for g in scores["pairs"] if g["channel"]=="all"]==[7,12,8],
            "missing experimental marker")
    spans = displayed(root/"contours.csv")
    for rec in scores["contours"]:
        count = sum(b-a+1 for _,a,b in spans[rec["ink"]])
        forward,reverse = rec["ink_to_path"],rec["path_to_ink"]
        require(forward["count"]==count and reverse["count"]==10000,"pixel or arc count")
        for q in (forward,reverse):
            equal(q["fraction"],q["within"]/q["count"])
            require(0<=q["median"]<=q["p95"]<=q["maximum"],"invalid distances")
        require(rec["missing"]==rec["near_other"]+rec["still_missing"]==10000-reverse["within"],
                "unaccounted pixels")
        equal(rec["match"],min(forward["fraction"],reverse["fraction"])>=.9)
        if rec["anchor"]==220 and rec["ink"]=="purple":
            require(not rec["match"] and forward["within"]==count and
                    rec["missing"]==1512 and rec["still_missing"]==0,"keep reverse deficit")
        else:
            equal(rec["match"],rec["ink"]=="green" and rec["anchor"]==500)
    for ref in scores["pressure"]:
        equal(ref["work8_j"],ref["work16_j"],1e-7)
        require(0<=ref["pressure_error_mmhg"]<.01 and 0<=ref["volume_error_ml"]<.01,
                "phase-matched pressure check")
        for r in scores["loops"]:
            if r["anchor"]==ref["anchor"]:
                require(r["beat"]==ref["beat"] and abs(r["start"]-ref["start"])<1e-4 and
                        abs(r["period"]-ref["period"])<1e-5,"reference beat mismatch")
                equal(r["dv"],r["mv_ml"]-r["av_ml"],1e-8)
                equal(r["dp"],.1*r["dv"],1e-10)
                require(0<=r["residual_ml"]<1e-8 and 0<=r["gap"]<.01,
                        "PV balance or path deviation")
                equal(r["gauss_delta_j"],r["work_j"]-ref["work16_j"])
                equal(r["work_j"],ref["work16_j"],1e-5)
    with (root/"preview.csv").open(encoding="ascii",newline="") as f:
        traces = samples(csv.DictReader(f))
    check_cycles(traces,scores,8000,True)
    if exe:
        raw = subprocess.check_output([exe,"loops","source","0","2000"],text=True)
        check_cycles(samples(csv.DictReader(io.StringIO(raw))),scores,2000,False)
    print("PLOS Figures 3, 6, 7 | 122 simulated and 27 experimental readings, 32 shared ratios")
    print("PV | preserved purple reverse coverage below 90%, green timing hypothetical")
    return dict(scores=scores,dots=dots,waves=waves,spans=spans,traces=traces,
                axes=dict(v=[VOL.scale,VOL.offset],p=[PRESS.scale,PRESS.offset]))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence",type=Path,default=HERE/"evidence")
    p.add_argument("--exe",type=Path)
    p.add_argument("--archive",type=Path)
    p.add_argument("--series",type=Path,default=HERE.parent/"evidence")
    args = p.parse_args()
    check(args.evidence,args.exe,args.archive,args.series)
