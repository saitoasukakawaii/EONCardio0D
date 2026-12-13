"""Verify EON algebra, then report (but do not accept) errors against Fig. 4."""
import csv
from pathlib import Path
import sys
import numpy as np

root=Path(sys.argv[1])
obs=np.loadtxt(root/"observations.csv",delimiter=",",skiprows=1)
ms,vl,vr,pl,pr=obs.T
if not np.array_equal(ms,np.arange(0,800,8)) or not np.isfinite(obs).all():
    raise ValueError("Reference coverage")
t=ms/1000
with (root/"pressure.csv").open() as f:
    data=list(csv.DictReader(f))
if len(data)!=300:
    raise ValueError("Case coverage")
summary=["case,phase,ts_ms,LV_peak,LV_fig_peak,LV_RMSE,RV_peak,RV_fig_peak,RV_RMSE,volume_bias_mL,algebra_max"]
for case in ("printed","ordered","ordered_both"):
    rows=[row for row in data if row["case"]==case]
    if [int(row["ms"]) for row in rows]!=ms.tolist():
        raise ValueError("Time mismatch")
    ts,el,er,l,r=np.array([[float(row[c]) for c in ("ts","eL","eR","P_LV","P_RV")] for row in rows]).T
    g=1/(.8**-4+1.1**-4)
    peak=.4299-.204*g if case=="printed" else .2259+.204*g
    # Independent piecewise activation + septal displacement.
    fs=1-vl[0]/380
    fr=fs if case=="ordered_both" else 1
    shape=np.where(t<=peak,1-np.exp(-t/.4),(1-np.exp(-peak/.4))*np.exp((peak-t)/.02))
    a,b=.07/fs+6*fs*shape,.05/fr+1.2*fr*shape
    z=(a*vl-b*vr)/(45+a+b)
    err=np.max(np.abs([l-a*(vl-z),r-b*(vr+z)]))
    np.testing.assert_allclose([ts,el,er],[peak+0*t,a,b],rtol=0,atol=1e-11)
    if not err<1e-8:
        raise ValueError((case,err))
    # Eliminating Es from (5)-(6) gives pl/el + pr/er = vl + vr.
    residual=pl/el+pr/er-vl-vr
    np.savetxt(root/(case+".csv"),np.column_stack((ms,pl,l,l-pl,pr,r,r-pr,residual)),
               delimiter=",",header="ms,PL_fig,PL,deltaL,PR_fig,PR,deltaR,volume_residual_mL",comments="")
    for phase,k in [("cycle",t>=0),("fall",(.296<=t)&(t<.4)),("late",t>=.4)]:
        vals=[1000*peak]
        for y,ref in ((l,pl),(r,pr)):
            vals.extend([max(y[k]),max(ref[k]),np.mean((y[k]-ref[k])**2)**.5])
        vals.extend([residual[k].mean(),err])
        summary.append(",".join([case,phase]+[f"{v:.10g}" for v in vals]))
    for j in (25,40,75):
        print("POINT",case,ms[j],l[j],pl[j],r[j],pr[j],residual[j])
for line in summary:
    print("SUMMARY",line)
(root/"summary.csv").write_text("\n".join(summary)+"\n")
