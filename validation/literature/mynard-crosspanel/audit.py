"""Independent source-figure compatibility check; no production kernel.
The input is the already archived digitization of Mynard 2012 Figs 4/5.
The uncertainty envelope is an engineering sensitivity, not a confidence interval.
"""
import argparse
import bisect
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "replay" / "mynard2012"
AMAX = {"mild": 3.4, "severe": 1.02}
AREA_PAD = 2 / 47.6
ZETA_PAD = 2 / 792
SHIFT = .005
SCALE = .01
SCREEN = .05

def rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def interp(times, values, t):
    if not times[0] <= t <= times[-1]:
        raise ValueError("No extrapolation of figure curves")
    k = bisect.bisect_left(times, t)
    if k == 0 or times[k] == t:
        return values[k]
    return values[k-1] + (values[k]-values[k-1])*(t-times[k-1])/(times[k]-times[k-1])

def compare(area_rows, opening_rows, name):
    amax = AMAX[name]
    a = [(int(r["pixel"]), float(r["area_cm2"])) for r in area_rows if r["case"] == name]
    z = [(float(r["time_s"]), float(r["zeta"])) for r in opening_rows if r["case"] == name]
    if not a or not z or any(y[0] <= x[0] for x,y in zip(a,a[1:])) or any(y[0] <= x[0] for x,y in zip(z,z[1:])):
        raise ValueError("Invalid digitized time grid")
    times, values = zip(*z)
    if not all(math.isfinite(v) for _,v in a+z) or not all(0 <= v <= 1 for v in values):
        raise ValueError("Invalid figure ordinates")
    result = []
    lower, upper = 0., math.inf
    plateau = 0
    for pixel, observed in a:
        t = (pixel-a[0][0])*.2/148
        d = SHIFT+SCALE*t
        left, right = t-d, t+d
        # Use only fully overlapping windows, never extrapolate.
        if left < times[0] or right > times[-1]:
            continue
        segment = [interp(times, values, left),interp(times, values, right)]
        segment.extend(values[bisect.bisect_right(times,left):bisect.bisect_left(times,right)])
        zl, zh = max(0.,min(segment)-ZETA_PAD), min(1.,max(segment)+ZETA_PAD)
        al, ah = max(0.,observed-AREA_PAD), observed+AREA_PAD
        center = interp(times,values,t)
        # Each point is allowed its OWN time/ordinate perturbations.
        # Therefore this lower bound also applies to any coherent global
        # time shift/scale inside the stated engineering envelope.
        distance = max(0.,amax*zl-ah,al-amax*zh)
        if zl >= .9:
            plateau += 1
            lower=max(lower,al/zh)
            upper=min(upper,ah/zl)
        result.append(dict(case=name,pixel=pixel,time_s=t,area_cm2=observed,zeta=center,
            area_lower_cm2=al,area_upper_cm2=ah,zeta_lower=zl,zeta_upper=zh,
            original_absolute_error_cm2=abs(amax*center-observed),
            robust_error_lower_bound_cm2=distance))
    if not result or plateau == 0:
        raise ValueError("Insufficient common support")
    nominal = sum(r["original_absolute_error_cm2"] for r in result)/len(result)/amax
    robust = sum(r["robust_error_lower_bound_cm2"] for r in result)/len(result)/amax
    return dict(case=name,table_amax_cm2=amax,common_points=len(result),plateau_points=plateau,
        nominal_mae_over_table_amax=nominal,robust_mae_lower_bound_over_table_amax=robust,
        plateau_compatible_amax_lower_cm2=lower,plateau_compatible_amax_upper_cm2=upper,
        table_inside_plateau_interval=lower <= amax <= upper,
        robustly_exceeds_original_area_screen=robust > SCREEN), result

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    paths=[ROOT/"fig4.csv",ROOT/"fig5.csv"]
    area,opening=map(rows,paths)
    summaries=[];detail=[]
    for case in AMAX:
        summary,data=compare(area,opening,case)
        summaries.append(summary);detail.extend(data)
    mild,severe=summaries
    # This asserts the independent diagnostic, not paper acceptance.
    assert mild["common_points"] == 156 and severe["common_points"] == 198
    assert mild["table_inside_plateau_interval"] and not mild["robustly_exceeds_original_area_screen"]
    assert not severe["table_inside_plateau_interval"] and severe["robustly_exceeds_original_area_screen"]
    assert abs(severe["robust_mae_lower_bound_over_table_amax"]-.16953156082029994)<1e-10
    report={"scope":"archived cross-panel area-opening compatibility only; historical severe acceptance remains failed",
        "source_files":{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in paths},
        "assumptions":{"absolute_time_shift_s":SHIFT,"relative_time_scale":SCALE,"area_pad_cm2":AREA_PAD,
            "opening_pad":ZETA_PAD,"original_area_screen":SCREEN},
        "cases":summaries}
    with (args.out/"pointwise.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(detail[0]));w.writeheader();w.writerows(detail)
    (args.out/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("EON_MYNARD_CROSSPANEL_REPORT "+json.dumps(report))

if __name__=="__main__":main()
