"""Compare publisher coordinates with native pressures and flows at fixed time.
All units are mmHg, mL/s, and s. No amplitude or phase fitting.
"""
import argparse
from pathlib import Path
import csv
from math import sqrt, isfinite
from bisect import bisect_right
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PANELS = {
    # field, column, ordinate tick centers, first label, tick increment
    "a": ("Ppul", 3, [77.2,115.85,154.2,192.8], 30, -5),
    "b": ("Pao", 1, [50.8,86.5,122.2,158.0,193.8], 110, -10),
    "c": ("Qpa", 4, [264.8,298.2,331.8,365.2,398.55], 400, -100),
    "d": ("Qsa", 2, [269.8,303.0,336.1,369.35,402.55], 400, -100),
}
T = .8
CASES = ("table","history")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path):
    with path.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def save(path, fields, rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(fields.split())
        for row in rows:
            w.writerow([format(v,".12g") if isinstance(v,float) else v for v in row])


def scale(panel):
    _,_,ticks,first,step=PANELS[panel]
    y=mean(ticks)
    k=step*sum(i*(v-y) for i,v in enumerate(ticks))/sum((v-y)**2 for v in ticks)
    return k, first+step*(len(ticks)-1)/2-k*y


def timebase(panel):
    left,right=(46.05,328.95) if panel in "ac" else (389.2,672.)
    return left, 2*T/(right-left)


def readings():
    data={}
    for r in load(HERE/"observations.csv"):
        panel=r["panel"]
        b,x,top,bottom=[int(r[k]) for k in ("b_milli","x","y_top","y_bottom")]
        key=(panel,b)
        k,c=scale(panel)
        left,dt=timebase(panel)
        group=data.setdefault(key,{})
        require(x not in group and 0<=top<=bottom<444 and 0<x-left<2*T/dt, r)
        group[x]=((x-left)*dt,k*(top+bottom)/2+c)
    require({p:len(d) for p,d in data.items()}==
            {**{(p,40):282 for p in PANELS},("a",10):39,("a",23):41},"figure coverage")
    return data


def extract(native, data):
    # Last two complete beats, 28.0 to 29.6 s. Bound a column horizontally
    # with one pixel in either direction, including internal sample extrema.
    traces={}
    for case in CASES:
        with (native/(case+"_40.csv")).open() as f:
            reader=csv.reader(f)
            require(next(reader)==["t","Pao","Qsa","Ppul","Qpa","Vlv","Ppa"],case)
            a=[tuple(map(float,r)) for r in reader]
        require(len(a)==30000 and all(len(r)==7 and abs(r[0]-30*i/29999)<1e-10 and
                all(map(isfinite,r)) for i,r in enumerate(a)),case)
        traces[case]=a
    rows=[]
    for p,(_,col,*_) in PANELS.items():
        _,dt=timebase(p)
        for case,a in traces.items():
            ts=[r[0] for r in a]
            def interpolate(t):
                i=bisect_right(ts,t)
                u=(t-ts[i-1])/(ts[i]-ts[i-1])
                return (1-u)*a[i-1][col]+u*a[i][col]
            for x,(u,obs) in sorted(data[p,40].items()):
                t=35*T+u
                win=[interpolate(t-dt),interpolate(t+dt),interpolate(t)]
                win.extend(r[col] for r in a[bisect_right(ts,t-dt):bisect_right(ts,t+dt)])
                rows.append([p,case,x,win[2],min(win),max(win)])
    return rows


def analyze(data, samples):
    wave=[]
    extrema=[]
    values={}
    for row in samples:
        key=(row["panel"],row["source"],int(row["x"]))
        v,lo,hi=[float(row[n]) for n in ("value","lo","hi")]
        require(key not in values and all(map(isfinite,(v,lo,hi))) and lo<=v<=hi,row)
        values[key]=(v,lo,hi)
    require(len(values)==2256,"native sample count")
    for p,(field,*_) in PANELS.items():
        dy=1.5*abs(scale(p)[0])
        for case in CASES:
            pairs=[]
            for x,(t,y) in sorted(data[p,40].items()):
                v,lo,hi=values[p,case,x]
                pairs.append((t,y,v,max(0.,lo-y-dy,y-hi-dy)))
            _,y,v,excess=zip(*pairs)
            diffs=[s-r for r,s in zip(y,v)]
            rmse=sqrt(mean(d*d for d in diffs))
            wave.append([field,case,len(v),min(y),max(y),min(v),max(v),mean(diffs),rmse,
                         100*rmse/(max(y)-min(y)),sum(e==0 for e in excess),max(excess)])
    targets=load(HERE.parent/"varanis-pulmonary/metrics.csv")
    for b in (10,23,40):
        for beat in (0,1):
            ys=[y for t,y in data["a",b].values() if beat*T<=t<(beat+1)*T]
            require(len(ys)>=10 and min(ys)<15 and max(ys)>25,"missing extrema")
            pp=max(ys)-min(ys)
            for case in CASES:
                r,=[r for r in targets if r["source"]==case and float(r["b"])==b/1000]
                model=float(r["pp_pul"])
                extrema.append([b,beat+1,case,len(ys),min(ys),max(ys),pp,model,model-pp])
    return wave,extrema


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--native",type=Path,help="Directory produced by varanis-pulmonary/pulmonary.py")
    ap.add_argument("--out",type=Path,default=ROOT/"results/varanis-figure")
    args=ap.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    data=readings()
    path=HERE/"samples.csv"
    if args.native:
        path=args.out/"samples.csv"
        save(path,"panel source x value lo hi",extract(args.native,data))
    wave,extrema=analyze(data,load(path))
    save(args.out/"wave.csv","quantity source n fig_min fig_max eon_min eon_max bias rmse nrmse_pct within max_excess",wave)
    save(args.out/"extrema.csv","b_milli beat source n fig_min fig_max fig_pp eon_pp error",extrema)
    for r in wave+extrema:
        print(*(round(v,4) if isinstance(v,float) else v for v in r))


if __name__=="__main__":
    main()
