"""Reduce full native trajectories to reproducible beat and window checks."""
import argparse
import csv
from pathlib import Path

import numpy as np

from measures import digital, per_beat, phase_cases, samples
from simulate import CASES, MATRIX, key
from sources import source
from spec import BEAT_KEYS, DRIFT, GRID, require


def write(path,rows):
    with path.open("x",encoding="ascii",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def beats(directory):
    b = np.genfromtxt(directory/"beats.csv",delimiter=",",names=True)
    require(len(b)>0 and all(np.isfinite(b[x]).all() for x in b.dtype.names),"beat data")
    return b


def ledger(path):
    with (path/"balance.csv").open(encoding="ascii",newline="") as f:
        row, = csv.DictReader(f)
    return {key:float(value) for key,value in row.items()}


def check_beat(b,entry):
    n = len(b)
    require(entry["beats"]==n and np.array_equal(b["beat"],np.arange(n)) and
            b["t_s"][0]==0 and np.all(b["period_s"]>0),"cycle index")
    require(abs(b["t_s"]+b["period_s"]-np.r_[b["t_s"][1:],entry["last_start_s"]]).max()<1e-11
            and abs(b["period_s"]*b["hr_bpm"]-60).max()<1e-10,"cycle clock")
    require(np.all(b["lv1_ml"][:-1]==b["lv0_ml"][1:]),"LV continuity")
    for a in ("lv_tmin","lv_tmax","ao_tmin","ao_tmax"):
        require(np.all(b[a]>=b["t_s"]-1e-10) and
                np.all(b[a]<=b["t_s"]+b["period_s"]+1e-10),"extrema times")
    for valve in ("av","mv"):
        back,moved = b[valve+"_back_ml"],b[valve+"_ml"]
        sub,rev = b[valve+"_drain_ml"],b[valve+"_drain_back_ml"]
        require(np.all(back>=0) and np.all(rev>=-1e-8) and np.all(rev<=back+1e-8) and
                np.all(sub+rev>=-1e-8) and np.all(moved+back>=sub+rev-1e-8),"directional flow")
    delta = b["lv1_ml"]-b["lv0_ml"]
    wrapped = b["lv_tmin"]<b["lv_tmax"]
    transport = delta-b["mv_ml"]+b["av_ml"]
    span = b["lv_max"]-b["lv_min"]
    defect = span-(b["av_drain_ml"]-b["mv_drain_ml"]+wrapped*delta)
    require(abs(transport-b["lv_error_ml"]).max()<1e-10 and
            abs(defect).max()<=DRIFT and abs(transport).max()<=DRIFT,"beat conservation")
    return dict(lv_error=float(abs(transport).max()),span_error=float(abs(defect).max()),
                wrapped=int(wrapped.sum()))


def save_beats(path,b):
    def column(name):
        return (b["lv_tmin"]<b["lv_tmax"]).astype(int) if name=="wrap" else b[name]
    # Keep sufficient precision for the offline balance calculation.
    with path.open("x",encoding="ascii",newline="") as f:
        np.savetxt(f,np.column_stack([column(k) for k in BEAT_KEYS]),fmt="%.14g",
                   header=",".join(BEAT_KEYS),comments="",delimiter=",")


def run_info(root,case,primary):
    mode,setting,hz,strict = case
    path = root/key(*case)
    row = ledger(path)
    require(row["hz"]==hz and row["cap"]==(.4 if strict else 1.6) and
            row["n40"]==36923 and row["n80"]==73846,"run configuration")
    require(0<=row["max_drift_ml"]<=DRIFT and
            max(row["upper_peak_ml"],row["lower_peak_ml"])<row["limit_ml"],"wall or inventory")
    b = beats(path)
    d = samples(path,40000)
    a = digital(d)
    other = digital(samples(path,80000))
    info = dict(mode=mode,setting=setting,strict=int(strict),**row,**check_beat(b,row),
                **a.extras,objective=a.objective(),
                resolution=float(abs(a.value-other.value).max()))
    ref = primary[mode,setting]
    require(len(ref[0])==len(b),"number of completed beats changes with step size")
    info["phase_s"] = float(abs(b["t_s"]-ref[0]["t_s"]).max())
    info["max_lv"] = float(abs(d[1]-ref[1][1]).max())
    info["max_ao"] = float(abs(d[2]-ref[1][2]).max())
    info["max_window"] = float(abs(a.value-ref[2].value).max())
    info["grid_pass"] = int(info["max_window"]<=GRID)
    return info


def scores(measure,setting,name,archive):
    return [dict(setting=setting,mode=name,**s) for s in measure.compare(setting,archive)]


def summarize(root,output,archive):
    main,checks,windows,phase = {},[],[],[]
    for setting in range(3):
        modes = list(CASES)+(["seed"] if setting==0 else [])
        for mode in modes:
            path = root/key(mode,setting,8000,False)
            b = beats(path)
            x = samples(path,40000)
            center = digital(x)
            main[mode,setting] = (b,x,center)
            extra = {mode:center}
            if mode=="source":
                save_beats(output/f"beats-{setting}.csv",b)
                extra.update(sample80=digital(samples(path,80000)),following=digital(x,True),
                             beat=per_beat(b,False),net=per_beat(b,True))
                phase.extend(phase_cases(x,setting,archive))
            for name,m in extra.items():
                checks.extend(scores(m,setting,name,archive))
                windows.extend(m.records(setting,name))
    trials = [run_info(root,case,main) for case in MATRIX]
    write(output/"runs.csv",trials)
    write(output/"comparison.csv",checks)
    write(output/"windows.csv",windows)
    write(output/"origins.csv",phase)
    for mode in dict.fromkeys(x["mode"] for x in checks):
        group = [x for x in checks if x["mode"]==mode]
        print(mode,len(group),"channels",sum(x["passed"] for x in group),"of",15*len(group),
              "windows",sum(x["engineering"] for x in group),"amplitudes",
              sum(x["printed"] for x in group),"at printed precision")
    print("max drift",max(x["max_drift_ml"] for x in trials),
          "max LV and span errors",max(x["lv_error"] for x in trials),
          max(x["span_error"] for x in trials),"max step effect on windows",
          max(x["max_window"] for x in trials))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw",type=Path)
    p.add_argument("archive",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    summarize(args.raw,args.output,source(args.archive)[0])
