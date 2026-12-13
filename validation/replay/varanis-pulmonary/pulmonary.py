"""Varanis 2026, §3.5: keep C5(15)=2.67, preserve initial pressures."""
import csv
import math
from pathlib import Path
import subprocess
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import yaml
from scipy.integrate import solve_ivp

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
OUT=ROOT/"results/varanis-pulmonary"
GRID=np.linspace(0,30,30000)
CASES=[(tag,r,b) for tag,r in (("table",.003761),("history",.03376)) for b in (0.,.010,.023,.040)]


def reference(r,b,method):
    x0=[71.112,8.88,70.52,67.34,3.33,105.52,13.42,.786,13.40,23.84,11.30,112.76]
    def rhs(t,y):
        ao,sa,sys,sv,ra,rv,pa,qa,pul,qv,la,lv=y
        u=t%.8
        a=.5*(1-math.cos(5*math.pi*u)) if u<.4 else 0.
        pl=50*a+(.1+1.375*a)*lv
        pr=24*a+(.03+.328*a)*rv
        av=max(pl-ao,0)/.083751
        tv=max(ra-pr,0)/.003751
        pv=max(pr-pa,0)/.021251
        mv=max(la-pl,0)/.003751
        return [(av-sa)*math.exp(.023*ao)/1.47,(ao-sys-.0675*sa)/.0008251,
                (sa-sv)/1.46,(sys-ra-sv)/.0036,(sv-tv)/20,tv-pv,
                (pv-qa)/.09,(pa-pul-r*qa)/.0007501,(qa-qv)*math.exp(b*(pul-15))/2.67,
                (pul-la-.1013*qv)/.00308,(qv-mv)/46.7,mv-av]
    z=solve_ivp(rhs,(0.,30.),x0,t_eval=GRID,method=method,rtol=1e-6,atol=1e-9)
    if not z.success:
        raise ValueError(z.message)
    return z.y[[0,1,8,7,11,6]].T


def measures(x):
    if x.shape!=(30000,6) or not np.isfinite(x).all():
        raise ValueError("bad trace")
    indices=[]
    for k in range(27,37):
        a,q,p,u,v,d=x[(GRID>=k*.8)&(GRID<(k+1)*.8)].T
        indices.append([min(p),max(p),np.ptp(p),np.ptp(d),min(a),max(a),
                        np.ptp(a),np.mean(a),np.ptp(v),max(q),max(u)])
    return np.mean(indices,axis=0)


def run(spec):
    tag,r,b=spec
    prefix="source_" if tag=="history" else ""
    c=yaml.safe_load((HERE.parent/"arteries/native"/(prefix+"nominal.yaml")).read_text())
    nodes={m["name"]:m for m in c["modules"]}
    assert nodes["Qpa"]["R"]==r and c["modules"][5]["name"]=="PUL"
    A=2.67*math.exp(15*b)
    src=OUT/(tag+"_"+str(round(1000*b))+".yaml")
    c["title"]="Varanis 2026 / pulmonary sweep / "+src.stem
    if b:
        nodes["PUL"].update(C=A,beta=b,Vinit=-A*math.expm1(-13.4*b)/b)
    src.write_text(yaml.safe_dump(c,sort_keys=False))
    with src.with_suffix(".csv").open("w") as f:
        proc=subprocess.run([ROOT/"build/varanis-trace",src],stdout=f,stderr=subprocess.PIPE,
                            check=True,text=True)
    y=np.loadtxt(src.with_suffix(".csv"),delimiter=",",skiprows=1)
    np.testing.assert_allclose(y[:,0],GRID,atol=1e-12,rtol=0)
    native=measures(y[:,1:])
    out=[tag,r,b,A,nodes["PUL"]["Vinit"],float(proc.stderr),*native]
    checks=[]
    for method in (["RK45","Radau"] if b==.04 else ["RK45"]):
        x=reference(r,b,method)
        delta=np.abs(native-measures(x))
        idx=GRID>=21.6
        err=np.sqrt(np.mean((x[idx]-y[idx,1:])**2,axis=0))
        checks.append([tag,b,method,*err,max(delta[:9]),max(delta[9:])])
    return out,checks


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        data=list(pool.map(run,CASES))
    for name,keys,rows in [
        ("metrics","source R6 b A initial_ml drift pmin pmax pp_pul pp_pa DBP SBP pp_ao MAP SV Qsa_max Qpa_max",
         [u for u,_ in data]),
        ("numeric","source b scheme ao_rmse sa_rmse pul_rmse qa_rmse lv_rmse pa_rmse max_pressure_or_volume max_peak_flow",
         [k for _,d in data for k in d])]:
        with (OUT/(name+".csv")).open("w",newline="") as f:
            w=csv.writer(f,lineterminator="\n")
            w.writerow(keys.split())
            w.writerows(rows)
        for row in rows:
            print(row)
    if any(s[-2]>.05 or s[-1]>.5 for _,d in data for s in d):
        raise ValueError("check solver discrepancies")


if __name__=="__main__":
    main()
