"""New native module against source equations. No historical washout or 260-coefficient replay."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
from scipy.linalg import expm

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"validation"/"literature-refresh"/"doyle2021"))
from doyle2021 import parameters, matrix, fixed, flow

def reference(p):
    x,xd,_,_=fixed(p)
    rows=[]
    for s,init,frac,offset in ((False,x,.7,0.),(True,xd,.3,.7)):
        for f in np.linspace(0.,1.,101):
            v=(expm(frac*p["T"]*f*matrix(p,s))@np.r_[init,1.])[:-1]
            rows.append(np.r_[offset+frac*f,int(s),v,flow(p,s,v)[1]])
    return np.array(rows)

def independent_tangent(p,key,i):
    h=1e-5
    a,b=copy.deepcopy(p),copy.deepcopy(p)
    a[key][i]*=1+h;b[key][i]*=1-h
    return (fixed(a)[0]-fixed(b)[0])/(2*h)*1000.

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--exe",required=True,type=Path)
    ap.add_argument("--out",required=True,type=Path)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    limits={"volume_ml":.02,"pressure_mmhg":.02,"flow_L_min":.02,
            "tangent_ml":.02,"ledger_ml":1e-7,"closure_ml":1e-6,
            "inventory_ml":1e-6,"tangent_residual_ml":1e-6}
    scores={};passed=True
    for case in ("biv","healthy","failing"):
        p=parameters(case);ref=reference(p);n=5 if case=="biv" else 4
        np.savetxt(a.out/(case+"-reference.csv"),ref,delimiter=",")
        tangents={"Cv":independent_tangent(p,"C",1),"Rc":independent_tangent(p,"R",1)}
        scores[case]={}
        for count in (1000,2000):
            run=subprocess.run([str(a.exe.resolve()),case,str(count)],text=True,capture_output=True)
            path=a.out/f"{case}-{count}.csv";path.write_text(run.stdout)
            (a.out/f"{case}-{count}.log").write_text(run.stderr)
            if run.returncode: raise RuntimeError(run.stderr)
            x=np.loadtxt(path,delimiter=",",skiprows=1)
            assert x.shape==ref.shape==(202,n+10)
            assert np.isfinite(x).all() and np.allclose(x[:,:2],ref[:,:2],rtol=0,atol=2e-13)
            assert x[100,0]==x[101,0] and np.array_equal(x[100,2:2+n],x[101,2:2+n])
            d=np.abs(x-ref)
            lines=run.stderr.splitlines();h=lines[0].split()
            assert h[0]=="closure" and h[2]=="inventory" and h[4]=="ledger"
            score=dict(volume_ml=float(1000*d[:,2:2+n].max()),
                       pressure_mmhg=float(d[:,2+n:5+n].max()),
                       flow_L_min=float(d[:,5+n:].max()),
                       closure_ml=float(h[1]),inventory_ml=float(h[3]),ledger_ml=float(h[5]),
                       tangent_ml=0.,tangent_residual_ml=0.)
            for line in lines[1:]:
                key,*v=line.split();data=np.array(v,dtype=float)
                assert key in tangents and data.shape==(n+1,)
                score["tangent_ml"]=max(score["tangent_ml"],float(abs(data[:-1]-tangents[key]).max()))
                score["tangent_residual_ml"]=max(score["tangent_residual_ml"],abs(float(data[-1])))
            assert len(lines)==3 and {line.split()[0] for line in lines[1:]}==set(tangents)
            passed &= all(np.isfinite(value) and value<=limits[key] for key,value in score.items())
            scores[case][str(count)]=score
        coarse,fine=scores[case]["1000"],scores[case]["2000"]
        for key in ("volume_ml","pressure_mmhg","flow_L_min","tangent_ml"):
            passed &= fine[key]<=max(0.4*coarse[key],2e-7)
    receipt={"numerical_passed":bool(passed),"scope":"new opt-in native phase solver; fixed-inventory source equations; no paper acceptance rerun",
             "limits":limits,"scores":scores}
    (a.out/"receipt.json").write_text(json.dumps(receipt,indent=2,allow_nan=False)+"\n")
    print(json.dumps(receipt,indent=2,allow_nan=False))
    if not passed: raise SystemExit(1)
if __name__=="__main__":
    main()
