"""Independent numerical integration of the corrected passive filling ODE."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp

P0, V0, K = 2.03, 7.14, 0.066
# The constitutive constants are from Zenker 2007, Methods / Figure 9.
# R, CVP, ESV and duration are synthetic prescribed inputs.
CASES = [(0.05,5.,10.),(0.2,8.,12.),(0.05,12.,15.),(0.1,0.,3.),
         (0.1,5.,40.),(0.05,5.,V0+np.log1p(5./P0)/K)]
LIMIT = 1e-8  # mL, fixed before execution

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("native",type=Path)
    ap.add_argument("out",type=Path)
    a=ap.parse_args()
    data=np.loadtxt(a.native,delimiter=",",skiprows=1)
    if data.shape!=(len(CASES)*201,3) or not np.isfinite(data).all():
        raise ValueError("Unexpected native output")
    t=np.arange(201)/200.
    rows=[]
    metrics=[]
    for i,(r,p,v) in enumerate(CASES):
        x=data[i*201:(i+1)*201]
        if not np.array_equal(x[:,0],np.full(201,i)) or not np.array_equal(x[:,1],t):
            raise ValueError("Sample coordinate mismatch")
        def rhs(_, y):
            return [max(0.,(p-P0*np.expm1(K*(y[0]-V0)))/r)]
        ref=solve_ivp(rhs,(0.,1.),[v],method="DOP853",rtol=1e-12,atol=1e-12,
                      max_step=.01,t_eval=t)
        if not ref.success:
            raise RuntimeError(ref.message)
        err=float(np.max(np.abs(x[:,2]-ref.y[0])))
        monotonic=bool(np.all(np.diff(x[:,2])>=-1e-12))
        eq=V0+np.log1p(p/P0)/K
        bounded=bool(np.max(x[:,2])<=max(v,eq)+1e-12)
        diode_closed=bool(np.all(np.abs(x[:,2]-v)<=1e-12)) if v>=eq-1e-12 else None
        metrics.append(dict(case=i,max_error_ml=err,monotonic=monotonic,bounded=bounded,diode_closed=diode_closed))
        rows.extend(np.column_stack((x,ref.y[0])))
    passed=all(m["max_error_ml"]<=LIMIT and m["monotonic"] and m["bounded"] and m["diode_closed"] is not False for m in metrics)
    a.out.mkdir(parents=True,exist_ok=True)
    np.savetxt(a.out/"comparison.csv",rows,delimiter=",",header="case,t,native_ml,reference_ml",comments="")
    report=dict(paper="10.1371/journal.pcbi.0030204",correction="10.1371/journal.pcbi.1007155",
                scope="corrected isolated fixed-CVP filling law; synthetic boundary fixtures; not full paper replication",
                limit_ml=LIMIT,cases=metrics,passed=passed)
    (a.out/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    if not passed: raise SystemExit(1)
if __name__=="__main__": main()
