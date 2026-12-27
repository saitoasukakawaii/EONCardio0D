"""Cross-formulation comparisons and small independent audit checkpoints."""
import argparse
import io
from pathlib import Path
import subprocess

import numpy as np

from measures import digital,samples
from simulate import LEVELS,key
from sources import source
from spec import COLUMNS,FLOW,PRESSURE,VOLUME,require
from summaries import beats,ledger,scores,write

def reference(root,setting,seconds,method="DOP853"):
    with np.load(root/f"{method}-{seconds}-{setting}.npz",allow_pickle=False) as z:
        require(z["setting"]==setting and z["seconds"]==seconds and z["method"]==method and
                z["tol"]==2e-11 and z["max_step"]==.0025,"pressure reference configuration")
        y,e = z["trace"],z["events"]
        require(y.shape==((2001 if seconds==10 else 36923),49) and
                np.isfinite(y).all() and np.isfinite(e).all() and
                np.allclose(e[:-1,0]+e[:-1,1],e[1:,0],rtol=0,atol=2e-12),
                "pressure reference layout")
        return y,e,dict(steps=int(z["steps"]),nfev=int(z["nfev"]))


def probe(exe,setting,hz,mode):
    text = subprocess.check_output([exe,"probe",mode,str(setting),str(hz)],text=True)
    require(text.splitlines()[0]==COLUMNS,"probe header")
    a = np.loadtxt(io.StringIO(text),delimiter=",",skiprows=1)
    require(a.shape==(2001,49) and np.isfinite(a).all(),"probe layout")
    return a


def compare(a,b):
    require(np.array_equal(a[:,:2],b[:,:2]),"different short clocks")
    d = abs(a-b)
    j,k = np.unravel_index(d[:,28:40].argmax(),(len(a),12))
    return dict(clock_s=float(d[:,2:4].max()),elastance=float(d[:,4:6].max()),
                pressure=float(d[:,6:17].max()),volume=float(d[:,17:28].max()),
                flow=float(d[:,28:40].max()),afferent=float(d[:,40].max()),
                effectors=float(d[:,41:].max()),q_time_s=float(a[j,0]),q_id=int(k),
                q_measured=float(a[j,28+k]),q_reference=float(b[j,28+k]),
                p_over=int((d[:,6:17]>PRESSURE).sum()),v_over=int((d[:,17:28]>VOLUME).sum()),
                q_over=int((d[:,28:40]>FLOW).sum()))


def short(exe,folder,output):
    pairs,spots = [],[]
    for setting in range(3):
        y,_,stats = reference(folder,setting,10)
        z,_,s = reference(folder,setting,10,"Radau")
        pairs.append(dict(setting=setting,mode="Radau",hz=0,**s,**compare(z,y)))
        ticks = {0,1,20,39,40,41,165,166,167,399,400,401,999,1000,1001,1297,1945,2000}
        ticks.update(range(0,len(y),64))
        for mode in ("source","crossings"):
            for hz in (*LEVELS,16000):
                trial = probe(exe,setting,hz,mode)
                row = compare(trial,y)
                ticks.add(round(200*row["q_time_s"]))
                pairs.append(dict(setting=setting,mode=mode,hz=hz,**stats,**row))
        for i in sorted(ticks):
            spots.append(dict(setting=setting,i=i,**dict(zip(COLUMNS.split(","),y[i]))))
    write(output/"short.csv",pairs)
    write(output/"checkpoints.csv",spots)
    print("short pressure controls",len(pairs),"checkpoints",len(spots))
    for mode in ("Radau","source","crossings"):
        group = [r for r in pairs if r["mode"]==mode]
        print(mode,"max p,v,q",*[max(x[k] for x in group) for k in ("pressure","volume","flow")],
              "over limit",*[sum(x[k] for x in group) for k in ("p_over","v_over","q_over")])


def long(folder,native,output,archive):
    checks,series,values = [],[],[]
    for i in range(3):
        y,events,stats = reference(folder,i,700)
        # The differential formulation stores stressed vein volumes.
        inventory = y[:,17:28].sum(axis=1)+y[:,47]+y[:,48]
        ref = y[:,[0,17,7,3]].T
        m = digital(ref)
        series.extend(m.records(i,"DOP853"))
        values.extend(scores(m,i,"DOP853",archive))
        for mode in ("source","crossings"):
            for hz in LEVELS:
                directory = native/key(mode,i,hz,False)
                b = beats(directory)
                require(len(events)==len(b)+1,"long beat count")
                data = samples(directory,40000)
                require(abs(ref[0]-data[0]).max()<3e-13,"long measurement times")
                a = digital(data)
                starts = np.r_[b["t_s"],ledger(directory)["last_start_s"]]
                dt = starts-events[:,0]
                current = np.searchsorted(starts,data[0],side="right")-1
                same = current==y[:,1]
                rates = abs(60/data[3]-60/ref[3])
                require(same.any() and abs(current-y[:,1]).max()<=1,
                        "nonadjacent native and reference beats")
                checks.append(dict(setting=i,mode=mode,hz=hz,**stats,beats=len(b),
                                   ref_drift=float(abs(inventory-1294.8859259259259).max()),
                                   start_s=float(abs(dt).max()),last_s=float(dt[-1]),
                                   period_s=float(abs(b["period_s"]-events[:-1,1]).max()),
                                   lv=float(abs(data[1]-ref[1]).max()),
                                   ao=float(abs(data[2]-ref[2]).max()),
                                   hr=float(rates.max()),same_beat_hr=float(rates[same].max()),
                                   clock_crossings=int((~same).sum()),
                                   window=float(abs(a.value-m.value).max()),
                                   objective=float(m.objective())))
    write(output/"long.csv",checks)
    write(output/"pressure_windows.csv",series)
    write(output/"pressure_scores.csv",values)
    print("700 s comparisons",len(checks),"passed windows",sum(x["passed"] for x in values))
    for item in checks:
        if item["hz"]==8000:
            print(item["setting"],item["mode"],"max clock",item["start_s"],
                  "max window",item["window"])


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("native",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("archive",type=Path)
    args = p.parse_args()
    short(args.exe.resolve(),args.folder,args.output)
    long(args.folder,args.native,args.output,source(args.archive)[0])
