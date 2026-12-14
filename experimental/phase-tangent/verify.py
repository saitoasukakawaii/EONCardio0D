"""Independent continuous fixed-period FD in paper coordinates.
Only new observable/transport derivatives: no historical washout or old 260-coefficient replay.
"""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
from scipy.integrate import solve_ivp
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"validation"/"literature-refresh"/"doyle2021"))
from doyle2021 import parameters, fixed, constitutive, flow

def solution(p):
    x,_,_,_=fixed(p)
    n=len(x)
    nq=5 if p["biv"] else 4
    idx=[3,4,5,6,7] if p["biv"] else [3,4,5,7]
    u=np.r_[x,np.zeros(nq)]
    rows=[]
    for s,frac,offset in ((False,.7,0.),(True,.3,.7)):
        c,b=constitutive(p,s)
        def rhs(t,z):
            dx,obs=flow(p,s,z[:n])
            return np.r_[dx,obs[idx]]
        dt=frac*p["T"]
        sol=solve_ivp(rhs,(0.,dt),u,method="DOP853",rtol=2e-12,atol=2e-14,
                      t_eval=np.linspace(0.,dt,101))
        if not sol.success: raise RuntimeError(sol.message)
        u=sol.y[:,-1]
        for t,z in zip(sol.t,sol.y.T):
            v=z[:n]
            rows.append(np.r_[offset+t/p["T"],int(s),v*1000.,(v-b)/c,
                              flow(p,s,v)[1][idx]/.06,z[n:]*1000.])
    return np.array(rows)

def reference(p,key):
    field,i={"Cv":("C",1),"Cls":("Cs",0),"Rc":("R",1)}[key]
    result=[]
    for h in (1e-4,1e-5):
        a,b=copy.deepcopy(p),copy.deepcopy(p)
        a[field][i]*=1+h;b[field][i]*=1-h
        u,v=solution(a),solution(b)
        assert np.array_equal(u[:,:2],v[:,:2])
        result.append(np.c_[u[:,:2],(u[:,2:]-v[:,2:])/(2*h)])
    return result[1],float(np.max(abs(result[0][:,2:]-result[1][:,2:])))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--exe",required=True,type=Path)
    ap.add_argument("--out",required=True,type=Path)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    limits=dict(volume_ml=.02,pressure_mmhg=.02,flow_ml_s=.05,transport_ml=.02,
                conservation_ml=1e-6,reference_fd=.002)
    scores={};passed=True
    for case in ("biv","healthy","failing"):
        p=parameters(case);n=5 if case=="biv" else 4;m=5 if case=="biv" else 4
        scores[case]={}
        for key in ("Cv","Cls","Rc"):
            ref,fd=reference(p,key)
            np.savetxt(a.out/f"{case}-{key}-ref.csv",ref,delimiter=",")
            passed &= fd<=limits["reference_fd"]
            scores[case][key]={}
            for count in (1000,2000):
                run=subprocess.run([str(a.exe.resolve()),case,key,str(count)],capture_output=True,text=True)
                path=a.out/f"{case}-{key}-{count}.csv";path.write_text(run.stdout)
                (a.out/f"{case}-{key}-{count}.log").write_text(run.stderr)
                if run.returncode: raise RuntimeError(run.stderr)
                x=np.loadtxt(path,delimiter=",")
                assert x.shape==ref.shape==(202,2+2*n+2*m)
                assert np.isfinite(x).all() and np.allclose(x[:,:2],ref[:,:2],rtol=0,atol=2e-13)
                assert x[100,0]==x[101,0] and np.array_equal(x[100,2:2+n],x[101,2:2+n])
                assert np.array_equal(x[100,2+2*n+m:],x[101,2+2*n+m:])
                d=abs(x-ref)
                ledger=np.array(run.stderr.split(),dtype=float)
                assert ledger.shape==(4,) and np.isfinite(ledger).all()
                score=dict(volume_ml=float(d[:,2:2+n].max()),
                    pressure_mmhg=float(d[:,2+n:2+2*n].max()),
                    flow_ml_s=float(d[:,2+2*n:2+2*n+m].max()),
                    transport_ml=float(d[:,2+2*n+m:].max()),
                    conservation_ml=float(abs(ledger).max()),reference_fd=fd)
                passed &= all(v<=limits[k] for k,v in score.items())
                scores[case][key][str(count)]=score
            for metric in ("volume_ml","pressure_mmhg","flow_ml_s","transport_ml"):
                coarse,fine=(scores[case][key][s][metric] for s in ("1000","2000"))
                passed &= fine<=max(.5*coarse,2e-5)
    out=dict(numerical_passed=bool(passed),scope="new discrete V/P/Q and signed cumulative branch transport derivatives vs independent continuous FD; fixed clock",limits=limits,scores=scores)
    (a.out/"receipt.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    print(json.dumps(out,indent=2,allow_nan=False))
    if not passed:raise SystemExit(1)
if __name__=="__main__":
    main()
