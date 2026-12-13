"""Independent hybrid DOP853 reference, no EON kernels imported."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import numpy as np
from scipy.integrate import solve_ivp

LO,HI=np.deg2rad([5.,75.])
RELEASES=[.125,.625,1.125,1.625]
LIMITS={"angle_rad":2e-4,"omega_rad_s":.03,"Q_ml_s":.10,
        "forward_ml":.02,"reverse_ml":.02,"net_ml":.04,"event_s":5e-6,"impact_speed":.03}

def dp(t):return 8*np.sin(2*np.pi*(t-.125))
def flow(t,x):
    theta=np.clip(x,LO,HI)
    p=dp(t)
    return 350*((1-np.cos(theta))/(1-np.cos(HI)))**2*np.sign(p)*np.sqrt(abs(p))
def free(t,y):
    x,w=y[:2]
    q=flow(t,x)
    return [w,5500*dp(t)*np.cos(np.clip(x,LO,HI))-50*w,max(q,0),max(-q,0)]
def hold(t,y):
    q=flow(t,y[0]);return [0,0,max(q,0),max(-q,0)]
def solve(rhs,a,b,y,event=None):
    s=solve_ivp(rhs,(a,b),y,method="DOP853",dense_output=True,events=event,
                max_step=.0002,rtol=2e-11,atol=2e-12)
    if not s.success:raise RuntimeError(s.message)
    return s
def reference(times):
    segments=[];events=[];a=0.;y=np.array([LO,0,0,0])
    for i,release in enumerate(RELEASES):
        held=solve(hold,a,release,y)
        segments.append((a,release,held.sol))
        y=held.y[:,-1]
        upper=(i%2==0)
        events.append(dict(kind="lower_release" if upper else "upper_release",time_s=release,omega_before=0))
        bound=HI if upper else LO
        def hit(t,x):return x[0]-bound
        hit.terminal=True
        hit.direction=1 if upper else -1
        stop=RELEASES[i+1] if i+1<len(RELEASES) else 2.
        s=solve(free,release,stop,y,hit)
        if len(s.t_events[0])!=1:raise RuntimeError("Expected impact missing")
        a=float(s.t_events[0][0]);y=s.y_events[0][0].copy()
        events.append(dict(kind="upper_impact" if upper else "lower_impact",time_s=a,omega_before=float(y[1])))
        segments.append((release,a,s.sol));y[0]=bound;y[1]=0
    final=solve(hold,a,2.,y);segments.append((a,2.,final.sol))
    result=[]
    for t in times:
        seg=next(s for s in reversed(segments) if s[0]<=t<=s[1])
        z=seg[2](t)
        result.append([z[0],z[1],flow(t,z[0]),z[2],z[3],z[2]-z[3]])
    return np.array(result),events

def main(exe,out):
    out.mkdir(parents=True,exist_ok=False)
    cmd=[str(exe.resolve()),str(out/"native")]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8")
    (out/"stdout.txt").write_text(p.stdout,encoding="utf-8");(out/"stderr.txt").write_text(p.stderr,encoding="utf-8")
    p.check_returncode()
    a=np.genfromtxt(out/"native/native.csv",delimiter=",",names=True)
    with (out/"native/events.csv").open(newline="") as stream:ev=list(csv.DictReader(stream))
    t=np.linspace(0,2,2001)
    if a.shape!=t.shape or not np.allclose(t,a["time_s"],rtol=0,atol=1e-14):raise ValueError("Sample grid")
    ref,refev=reference(t)
    names=["angle_rad","omega_rad_s","Q_ml_s","forward_ml","reverse_ml","net_ml"]
    np.savetxt(out/"reference.csv",np.column_stack([t,ref]),delimiter=",",header="time_s,"+",".join(names),comments="")
    (out/"reference_events.json").write_text(json.dumps(refev,indent=2)+"\n")
    checks={}
    for j,k in enumerate(names):
        d=a[k]-ref[:,j]
        checks[k]=dict(max_abs=float(np.max(np.abs(d))),limit=LIMITS[k])
    if len(ev)!=len(refev) or any(x["kind"]!=y["kind"] for x,y in zip(ev,refev)):raise ValueError("Event sequence")
    checks["event_s"]=dict(max_abs=max(abs(float(x["time_s"])-y["time_s"]) for x,y in zip(ev,refev)),limit=LIMITS["event_s"])
    checks["impact_speed"]=dict(max_abs=max(abs(float(x["omega_before"])-y["omega_before"]) for x,y in zip(ev,refev)),limit=LIMITS["impact_speed"])
    brackets=max(float(x["right_s"])-float(x["left_s"]) for x in ev)
    checks["event_bracket_s"]=dict(max_abs=brackets,limit=1.00001e-10)
    if not np.all((a["angle_rad"]>=LO-1e-14)&(a["angle_rad"]<=HI+1e-14)):
        raise ValueError("Invalid accepted valve angle")
    if any(float(x["omega_after"])!=0 for x in ev):raise ValueError("Contact reset")
    for k in ("forward_ml","reverse_ml"):
        if np.any(np.diff(a[k])<-1e-12):raise ValueError("Nonmonotone transport")
    for v in checks.values():v["passed"]=bool(np.isfinite(v["max_abs"]) and v["max_abs"]<=v["limit"])
    report=dict(scope="Synthetic prescribed-gradient KS leaflet; not closed-loop or literature verification",
                command=cmd,samples=len(t),events=ev,reference_events=refev,checks=checks,
                passed=all(v["passed"] for v in checks.values()))
    s=json.dumps(report,indent=2,allow_nan=False)+"\n";(out/"comparison.json").write_text(s);print(s)
    if not report["passed"]:raise SystemExit("Independent hybrid reference comparison failed")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();main(a.exe,a.out)
