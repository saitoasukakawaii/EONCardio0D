"""Separate analytic check, followed by an explicitly non-accepting comparison to Fig. 4."""
import csv
import json
import math
from pathlib import Path
from statistics import fmean
import sys

ROOT = Path(__file__).resolve().parent


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def ts(t):
    return .20+.17/(t**-4+(.318/.30)**4)


def independent(t,vl,vr,edv,ts0):
    peak=ts(.75)
    def elastic(age,base,amp,fs):
        q=amp*fs*(1-math.exp(-ts0/.08))
        if age<=peak:
            q*=(1-math.exp(-age/.08))/(1-math.exp(-peak/.08))
        else:
            q*=math.exp((peak-age)/.04)
        return base/fs+q
    l=elastic(t,.1,6.5,1-edv/900)
    r=elastic((t+.02)%.75,.033,1.5,1)
    # Eliminate the septal displacement. The two displaced volumes sum to vl+vr.
    vs=(l*vl-r*vr)/(45+l+r)
    return l*(vl-vs),r*(vr+vs)


def main(path):
    rows=read(path)
    vols=read(ROOT/"figure5.csv")
    refs={int(v["ms"]):((277-int(v["lv_y"]))*140/180,
                       (278-int(v["rv_y"]))*30/185)
          for v in read(ROOT/"figure4.csv")}
    if sorted(refs)!=list(range(25,750,25)) or len(rows)!=60:
        raise ValueError("Incomplete observations")
    with (path.parent/"comparisons.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["case","ms","chamber","pressure","figure4","error"])
        for label,t0 in (("nominal",.75),("reference_75bpm",.8)):
            batch=[r for r in rows if r["case"]==label]
            if [int(r["ms"]) for r in batch]!=list(range(0,750,25)):
                raise ValueError("Phase mismatch")
            errs=[[],[]]
            maxerr=0
            for r,v in zip(batch,vols):
                ms=int(r["ms"])
                vl=(530-int(v["lv_y"]))*80/146
                vr=(530-int(v["rv_y"]))*80/146
                if ms==0:
                    edv=vl
                p=independent(ms/1000,vl,vr,edv,ts(t0))
                for i,c in enumerate(["LV","RV"]):
                    z=float(r["P_"+c])
                    if not abs(z-p[i])<1e-8:
                        raise ValueError((label,c,ms,z,p[i]))
                    maxerr=max(maxerr,abs(z-p[i]))
                    if ms:
                        e=z-refs[ms][i]
                        writer.writerow([label,ms,c,z,refs[ms][i],e])
                        errs[i].append(e)
            for i,c in enumerate(["LV","RV"]):
                e=errs[i]
                print("SUMMARY",json.dumps(dict(case=label,chamber=c,peak_algebra=maxerr,
                    n=len(e),mae=fmean(map(abs,e)),rmse=math.sqrt(fmean(x*x for x in e)),
                    peak=max(float(r["P_"+c]) for r in batch[1:]),
                    figure_peak=max(p[i] for p in refs.values()))))


if __name__=="__main__":
    main(Path(sys.argv[1]))
