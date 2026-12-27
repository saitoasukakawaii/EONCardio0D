"""Compare observations against fixed window indices, never an optimized lag."""
import csv
from math import fsum, sqrt
from pathlib import Path
import sys

from calibration import NAMES,axes,indices,abscissa

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from spec import LIMIT,require
from sources import source

# Regression comparisons include the two plotted settings and the other reported solution.
CASES = ((3,0),(6,2),(7,2),(6,1),(7,1))
STAGES = (("start",1,3),("hold",4,9),("release",10,14))


def readings(path):
    fields = {"figure":int,"window":int,"time_s":int,"ink":str,"channel":str,"pixels":int}
    with path.open(encoding="ascii",newline="") as f:
        rows = [{k:fields.get(k,float)(v) if v else None for k,v in row.items()}
                for row in csv.DictReader(f)]
    expected = {(n,key,ink,k) for n in [3,6,7] for key in NAMES for k in indices(n)
                for ink in (("purple","pink") if n==7 else ("purple",))}
    require(len(rows)==len(expected),"invalid plotted sample count")
    for row in rows:
        n,key,k = row["figure"],row["channel"],row["window"]
        expected.remove((n,key,row["ink"],k))
        xaxis,yaxis = axes(n,NAMES.index(key))
        time = abscissa(n,k)
        require(row["time_s"]==time,"wrong time label")
        require(abs(2/abs(yaxis.scale)-row["two_pixels"])<1e-13,"wrong axis scale")
        visible = (row["pixels"]>0 if n==3 else row["pixels"]==137)
        require(all((row[a] is not None)==visible for a in ("reading","x_px","y_px")),
                "invalid visibility")
        if visible:
            require(abs(xaxis.pixel(time)-row["x_px"])<=(2.5 if n==3 else 7.5) and
                    abs(yaxis.value(row["y_px"])-row["reading"])<1e-12,"wrong grid position")
    return rows


def load_sequences(root,archive=None):
    waves = {}
    for filename,mode in (("windows.csv","source"),("pressure_windows.csv","DOP853")):
        with (root/filename).open(encoding="ascii",newline="") as f:
            data = {(int(r["setting"]),r["channel"],int(r["window"])):float(r["relative"])
                    for r in csv.DictReader(f) if r["mode"]==mode}
            waves[mode] = [[[data[i,key,k] for k in range(15)] for key in NAMES]
                           for i in range(3)]
    if archive is not None:
        waves["archive"] = source(archive)[0]
    return waves


def compare(rows,waves):
    results = []
    for n,setting in CASES:
        for mode,data in waves.items():
            errors = []
            for r in rows:
                if r["figure"]!=n or r["ink"]!="purple" or r["reading"] is None:
                    continue
                c,k = r["channel"],r["window"]
                level = data[setting][NAMES.index(c)]
                value = level[k]/level[k-1] if n==7 else level[k]
                error = abs(value-r["reading"])
                errors.append((error,error*2/r["two_pixels"],c,k,r["two_pixels"]))
            worst = max(errors)
            results.append(dict(figure=n,setting=setting,mode=mode,n=len(errors),
                                passed=sum(e[0]<=LIMIT for e in errors),
                                pixels5=sum(e[1]<=5 for e in errors),
                                maximum=worst[0],max_px=max(e[1] for e in errors),
                                worst_channel=worst[2],worst_window=worst[3],
                                rmse=sqrt(fsum(e[0]**2 for e in errors)/len(errors)),
                                misses=[[c,k] for d,_,c,k,_ in errors if d>LIMIT],
                                # Count robust mismatches for a ±2 px reading tolerance.
                                above_band=sum(d>LIMIT+band for d,_,_,_,band in errors)))
    return results


def adjacent(rows):
    """Cross-check plotted ratios only when both levels are visible."""
    lookup = {(r["figure"],r["channel"],r["window"]):r["reading"]
              for r in rows if r["ink"]=="purple"}
    pairs = []
    for key in NAMES:
        for k in indices(7):
            a,b = lookup[6,key,k-1],lookup[6,key,k]
            if a is not None and b is not None:
                error = b/a-lookup[7,key,k]
                pairs.append(dict(channel=key,window=k,delta=error))
    return pairs


def recovery(rows,waves):
    # Post hoc examination of consecutive SV discrepancies: the common
    # denominator cancels in the product. Retain the original scores.
    factor = {r["window"]:r["reading"] for r in rows if r["figure"]==7
              and r["ink"]=="purple" and r["channel"]=="SV"}
    out = []
    for k in (2,10):
        for mode,data in waves.items():
            sv = data[2][2]
            out.append(dict(window=k,mode=mode,printed=factor[k]*factor[k+1],
                            calculated=sv[k+1]/sv[k-1]))
    return out


def observed_pairs(rows):
    """Only matched, visible markers within Figure 7. No interpolation."""
    lookup = {(r["ink"],r["channel"],r["window"]):r["reading"]
              for r in rows if r["figure"]==7}
    groups = []
    for stage,start,stop in STAGES:
        for key in (*NAMES,"all"):
            errors = []
            for c in NAMES if key=="all" else (key,):
                for k in range(start,stop+1):
                    pink,model = (lookup[ink,c,k] for ink in ("pink","purple"))
                    if pink is not None and model is not None:
                        errors.append((abs(model-pink),c,k))
            peak,c,k = max(errors)
            groups.append(dict(stage=stage,channel=key,n=len(errors),
                               mae=fsum(e[0] for e in errors)/len(errors),
                               peak=peak,worst_channel=c,worst_window=k))
    return groups


def metrics(rows,waves):
    return dict(comparison=compare(rows,waves),adjacent=adjacent(rows),
                pairs=observed_pairs(rows),sv_products=recovery(rows,waves))
