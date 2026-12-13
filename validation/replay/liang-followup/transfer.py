"""Recover two effective constants using only 22 LV pressures, never RV targets."""
import csv
import hashlib
from io import StringIO
from pathlib import Path
import subprocess
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
OBS = HERE/"observations.csv"
if hashlib.sha256(OBS.read_bytes().replace(b"\r\n",b"\n")).hexdigest() != "046a704d83a38bc30cc7facb87372d8545490bde09a911f3a03ccc23e915c0a9":
    raise ValueError("check observations against 49083052130")
ms, vl, vr, pl, pr = np.loadtxt(OBS, delimiter=",", skiprows=1).T
late = (ms>=480) & (ms<=608)
fall = (ms>=320) & (ms<=352)
held = ~(late|fall)
ordered = 225.9+204/(.8**-4+1.1**-4)
printed = 429.9-204/(.8**-4+1.1**-4)


def direct(t, both):
    f = 1-vl[0]/380
    g = f if both else 1
    shape = np.where(ms<=t, 1-np.exp(-ms/400), (1-np.exp(-t/400))*np.exp((t-ms)/20))
    l, r = .07/f+6*f*shape, .05/g+1.2*g*shape
    z = (l*vl-r*vr)/(45+l+r)
    return np.array([l*(vl-z), r*(vr+z)])


def identify(both):
    # The additive term comes from late LV only. Find the time of peak
    # elastance, not a global lag, from the decaying LV branch by bisection.
    shift = np.mean(pl[late]-direct(ordered,both)[0,late])
    def mismatch(t):
        return np.mean(direct(t,both)[0,fall]+shift-pl[fall])
    lo, hi = 225.9, 320.
    if not mismatch(lo)<0<mismatch(hi):
        raise ValueError("no peak in decay bracket")
    for _ in range(50):
        mid = (lo+hi)/2
        if mismatch(mid)<0:
            lo = mid
        else:
            hi = mid
    return shift, (lo+hi)/2


def main(exe, out):
    out.mkdir(parents=True,exist_ok=True)
    summary, traces = [], [["ms","LV_subset","PL_fig","PR_fig"]]
    traces.extend([[int(t), "late" if late[j] else "fall" if fall[j] else "held", pl[j], pr[j]]
                   for j,t in enumerate(ms)])
    cases = [("printed",False,printed,0.)]
    for both in (False,True):
        offset, peak = identify(both)
        suffix = "_both" if both else "_LV"
        cases.extend([("ordered"+suffix,both,ordered,0.),
                      ("offset"+suffix,both,ordered,offset),
                      ("timing"+suffix,both,peak,offset)])
    for case,both,peak,offset in cases:
        req = "".join(f"{int(t)} {l} {r} {vl[0]} {peak} {offset} {int(both)}\n"
                      for t,l,r in zip(ms,vl,vr))
        response = subprocess.run([exe],input=req,capture_output=True,text=True,check=True)
        t, l, r = np.loadtxt(StringIO(response.stdout)).T
        np.testing.assert_array_equal(t, ms)
        maximum = np.max(np.abs(np.array([l,r])-direct(peak,both)-offset))
        if not maximum<1e-8:
            raise ValueError("disagreement with elimination")
        traces[0].extend([case+"_LV",case+"_RV"])
        for j,row in enumerate(traces[1:]):
            row.extend([l[j],r[j]])
        for phase,mask in [("all",ms>=0),("held",held),("activation",ms<296),
                           ("transition",(ms>=296)&(ms<320)),("relaxation",(ms>352)&(ms<480)),
                           ("late",ms>608)]:
            err = [np.sqrt(np.mean((a[mask]-b[mask])**2)) for a,b in ((l,pl),(r,pr))]
            summary.append([case,phase,mask.sum(),peak,offset,*err,l[mask].max(),r[mask].max(),maximum])
    for name,rows in (("curves",traces),("summary",[
            "case phase n Ts_ms P0_mmhg LV_rmse RV_rmse LV_peak RV_peak algebra_max".split(),*summary])):
        with (out/(name+".csv")).open("w",newline="") as f:
            csv.writer(f,lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]))
