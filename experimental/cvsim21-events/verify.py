"""Independent continuous-model check. Historical source strict failure stays open.

Replay the original pinned parameters/initial state. Compare new tolerances at
fixed physical control cadence; independent SciPy Radau integrates a prescribed
constant-HR full 21-volume model and a 4-second feedback forcing replay.
The latter uses recorded controls/activation events, not independent feedback.
"""
import argparse,json,hashlib,subprocess,math
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp
ROOT=Path(__file__).resolve().parents[2]
PKEY=["P"+str(i) for i in range(21)]
VKEY=["V"+str(i) for i in range(21)]
QKEY=["Q"+str(i) for i in range(24)]
IKEY=["I"+str(i) for i in range(24)]
CI=np.array([97,98,100,36,42,99,101,102,37,103,38,104,39,40,41,43,45,47,48,49,51])
ZI=np.array([136,137,139,77,83,138,140,141,78,142,79,143,80,81,82,84,85,86,87,88,89])
TH=np.array([0,1,4,5,14,15,16,17,18,19,20])
VEN=np.array([3,8,10,12]);NL=np.array([10,12,13])
# Independently assemble a 21x24 incidence matrix from ordered flow endpoints.
A=np.array([20,0,1,2,3,4,0,5,6,7,8,6,9,10,6,11,12,13,14,15,16,17,18,19])
B=np.array([0,1,2,3,4,15,5,6,7,8,13,9,10,13,11,12,13,14,15,16,17,18,19,20])
R=np.array([69,105,106,53,54,63,107,108,109,55,56,110,57,58,111,59,60,61,62,64,65,66,67,68])
G=np.array([0,1,2,3,4,5,6,7,8,9,10,11,12,13,14])
GI=np.array([0,1,2,4,5,6,7,8,10,11,13,14,16,17,18])
GS=np.array([-1,-1,-1,1,1,1,1,1,-1,1,-1,1,-1,-1,-1])
DIODE=np.array([0,4,16,19,20,23])
M=np.zeros((21,24));M[A,np.arange(24)]=-1;M[B,np.arange(24)]=1
FR=np.zeros(21);FR[[10,12,13]]=np.array([7,40,16])/63
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    x=np.genfromtxt(p,delimiter=",",names=True)
    assert np.all([np.isfinite(x[k]).all() for k in x.dtype.names])
    return x
def cols(y,keys):return np.column_stack([y[k] for k in keys])
def run(exe,params,init,out,mode,seconds,hz,rel):
    cmd=list(map(str,[exe.resolve(),params.resolve(),init.resolve(),out.resolve(),mode,seconds,hz,rel]))
    z=subprocess.run(cmd,capture_output=True,text=True)
    out.mkdir(parents=True,exist_ok=True)
    (out/"stdout.txt").write_text(z.stdout);(out/"stderr.txt").write_text(z.stderr)
    if z.returncode:raise RuntimeError(str(cmd)+" "+z.stderr)
    m=json.loads((out/"summary.json").read_text());y=read(out/"waveform.csv");ev=np.atleast_1d(read(out/"events.csv"))
    assert len(y)==seconds*hz+1 and m["control_updates"]==seconds*hz
    np.testing.assert_array_equal(y["time_s"],np.arange(seconds*hz+1)/hz)
    assert m["max_local_estimate"]<=1 and m["max_inventory_error_ml"]<=1e-7
    assert m["max_local_balance_ml"]<=1e-9 and m["max_heart_reset_volume_jump_ml"]==0
    assert m["max_heart_reset_pressure_jump_mmHg"]<=1e-7 and m["max_venous_remap_error_mmHg"]<=1e-8
    assert len(ev)>0 and np.all(np.diff(ev["time_s"])>0)
    v=cols(y,VKEY);q=cols(y,QKEY);I=cols(y,IKEY)
    assert v.min()>0 and q[:,DIODE].min()>=-1e-12
    ledger=v-v[0]-(I-I[0])@M.T+(y["loss_ml"]-y["loss_ml"][0])[:,None]*FR
    assert np.max(abs(ledger))<1e-7
    # Reconstruct phase exactly from independent piecewise-constant HR
    # samples. All atrial firings must be at the threshold or later if held.
    ae=ev[ev["atrial"]>0];ve=ev[ev["ventricular"]>0]
    assert len(ae)==m["atrial_events"] and len(ve)==m["ventricular_events"]
    grid=y["time_s"];hr=y["hr"]
    phase=np.r_[0,np.cumsum(hr[:-1]*np.diff(grid)/60)]
    def integ(t):
        i=min(len(grid)-2,max(0,np.searchsorted(grid,t,side="right")-1))
        return phase[i]+hr[i]*(t-grid[i])/60
    prev=0;extra=0
    for event in ae:
        t=float(event["time_s"]);p=integ(t)-integ(prev)
        assert p>=1-2e-9,(t,p)
        extra=max(extra,p-1);prev=t
    # Nonoverlap at ventricular resets and exact atrial refractory.
    if len(ve)>1:assert np.min(np.diff(ve["time_s"])-1.5*ve["Tv"][:-1])>=-1e-10
    if len(ae)>1:assert np.min(np.diff(ae["time_s"])-1.5*ae["Ta"][:-1])>=-1e-10
    return y,ev,dict(summary=m,independent_incidence_error_ml=float(np.max(abs(ledger))),max_refractory_phase_excess=extra,command=cmd)
def force(p,t,tilt):
    if not tilt or t<10:return p[31],np.zeros(15),0.,0.
    u=t-10.;T=4.;H=30.;a=np.pi/3;tau=276.
    q=p[74]/T*np.sin(a)/np.sin(85*np.pi/180)
    k=-np.expm1(-T/tau);qh=q*k*np.exp(-H/tau);lh=q*T-tau*qh
    if u<=T:
        angle=a*(1-np.cos(np.pi*u/T))/2;leak=q*(-np.expm1(-u/tau));loss=q*u-tau*leak
    elif u<=T+H:
        angle=a;leak=q*k*np.exp(-(u-T)/tau);loss=q*T-tau*leak
    elif u<=2*T+H:
        s=u-T-H;angle=a*(1+np.cos(np.pi*s/T))/2;leak=(qh+q)*np.exp(-s/tau)-q
        loss=lh-q*s+tau*(qh+q)*(-np.expm1(-s/tau))
    else:
        angle=0.;loss=(lh-q*T+tau*(qh+q)*k)*np.exp(-(u-2*T-H)/tau);leak=-loss/tau
    grav=.738*np.sin(angle);div=np.full(15,2.);div[[6,11,12,13]]=3
    return p[31]-3.5/.738*np.sin(a)*grav,p[121:136]*grav/div,leak,loss
def pulse(age,T):
    if age<=0 or age>=1.5*T:return 0.
    if age<=T:return (1-math.cos(math.pi*age/T))/2
    return (1+math.cos(2*math.pi*(age-T)/T))/2
def fields(p,v,t,clock,e,tilt):
    a,b,ta,tv,cr,cl,has=clock
    f=pulse(t-a,ta);g=pulse(t-b,tv) if has else 0.
    cap=p[CI].copy()
    cap[[15,16,19,20]]=1/(1/p[[43,45,49,51]]+(1/np.array([p[44],cr,p[50],cl])-1/p[[43,45,49,51]])*np.array([f,g,f,g]))
    zero=p[ZI].copy();zero[VEN]=e[4:]
    z=v-zero
    pressure=z/cap
    vm=p[71:74];pressure[NL]=2*vm/(np.pi*cap[NL])*np.tan(np.pi*z[NL]/(2*vm))
    th,grav,leak,loss=force(p,t,tilt);pressure[TH]+=th
    r=p[R].copy();r[[3,9,12,15]]=e[:4]
    dp=pressure[A]-pressure[B];dp[GI]+=GS*grav[G]
    dp[4]=pressure[3]+grav[3]-max(pressure[4],th)
    dp[DIODE]=np.maximum(0,dp[DIODE])
    q=dp/r
    return pressure,q,M@q-FR*leak
def state_clock(row):
    return (row["last_a"],row["last_v"],row["Ta"],row["Tv"],row["CR"],row["CL"],bool(row["has_v"]))
def effect(row):return np.array([row["R"+str(i)] for i in range(4)]+[row["V0_"+str(i)] for i in range(4)])
def check_wave(p,y,tilt):
    maxp=maxq=0.
    for row in y:
        a,b,_=fields(p,np.array([row[k] for k in VKEY]),row["time_s"],state_clock(row),effect(row),tilt)
        maxp=max(maxp,float(np.max(abs(a-np.array([row[k] for k in PKEY])))))
        maxq=max(maxq,float(np.max(abs(b-np.array([row[k] for k in QKEY])))))
    assert maxp<1e-8 and maxq<1e-7,(maxp,maxq)
    return {"pressure_reconstruction_mmHg":maxp,"flow_reconstruction_ml_s":maxq}
def independent(p,y,events,lo,hi,tilt):
    # Original constant-HR protocol uses a known analytical pulse schedule;
    # feedback replay is conditional on the recorded control samples/events,
    # not a validation of independent closed-loop feedback.
    x=y[(y["time_s"]>=lo)&(y["time_s"]<=hi)]
    v=np.array([x[0][k] for k in VKEY]);out=[v.copy()]
    const=not tilt
    for i in range(len(x)-1):
        t=float(x[i]["time_s"]);end=float(x[i+1]["time_s"]);e=effect(x[i])
        c=state_clock(x[i])
        boundaries=events[(events["time_s"]>t+1e-12)&(events["time_s"]<end-1e-12)]
        # New event data reconstruct the old/new pulse on each segment.
        for event in [*boundaries,None]:
            stop=end if event is None else float(event["time_s"])
            if const:
                period=60/p[90];s=math.sqrt(period);pr=p[118]*s
                # Known no-feedback clock: A at kT; V at kT+PR. Split
                # on native events (independently checked analytically below).
                mid=(t+stop)/2;aa=math.floor((mid+1e-12)/period)*period
                vv=math.floor((mid-pr+1e-12)/period)*period+pr
                c=(aa,vv,p[119]*s,p[120]*s,p[46],p[52],vv>=0)
            def rhs(time,z):return fields(p,z,time,c,e,tilt)[2]
            sol=solve_ivp(rhs,(t,stop),v,method="DOP853",rtol=2e-11,atol=2e-12,max_step=.001)
            assert sol.success;v=sol.y[:,-1];t=stop
            if event is not None:
                c=(event["last_a"],event["last_v"],event["Ta"],event["Tv"],event["CR"],event["CL"],bool(c[-1] or event["ventricular"]))
        out.append(v.copy())
    v=np.array(out);err=float(np.max(abs(v-cols(x,VKEY))))
    assert err<.015,(lo,hi,err)
    return {"start_s":lo,"end_s":hi,"samples":len(x),"max_volume_error_ml":err,
            "scope":"Analytic fixed-HR full network" if const else "Independent conditional feedback-forcing replay"}
def comparison(a,b):
    np.testing.assert_array_equal(a["time_s"],b["time_s"])
    return {"pressure_rms_mmHg":float(np.max(np.sqrt(np.mean((cols(a,PKEY)-cols(b,PKEY))**2,axis=0)))),
            "volume_rms_ml":float(np.max(np.sqrt(np.mean((cols(a,VKEY)-cols(b,VKEY))**2,axis=0)))),
            "flow_rms_ml_s":float(np.max(np.sqrt(np.mean((cols(a,QKEY)-cols(b,QKEY))**2,axis=0)))),
            "hr_rms_bpm":float(np.sqrt(np.mean((a["hr"]-b["hr"])**2)))}
def main():
    ap=argparse.ArgumentParser()
    for k in ("exe","archive","out"):ap.add_argument("--"+k,type=Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    params=a.archive/"parameters.txt";init=a.archive/"initial.txt"
    old=json.loads((ROOT/"experimental/cvsim21/receipt.json").read_text())["report"]
    assert old["strict_volume_tilt_status"]=="FAILED_ALL_FIVE_RESOLUTIONS"
    assert sha(params)==old["parameter_sha256"] and sha(init)==old["initial_sha256"]
    p=np.loadtxt(params)[:,1];report={"scope":"New continuous IPFM/implicit trapezoid; source discrete tilt failure unchanged","cases":{}}
    y,ev,r=run(a.exe,params,init,a.out/"off", "off",4,256,2e-7)
    period=60/p[90];aa=ev[ev["atrial"]>0]["time_s"];vv=ev[ev["ventricular"]>0]["time_s"]
    np.testing.assert_allclose(aa,np.arange(1,len(aa)+1)*period,rtol=0,atol=2e-10)
    np.testing.assert_allclose(vv,np.arange(len(vv))*period+p[118]*math.sqrt(period),rtol=0,atol=2e-10)
    r["independent"]=independent(p,y,ev,0,4,False);r.update(check_wave(p,y,False));report["cases"]["off"]=r
    print("EON_CASE "+json.dumps({"off":r},allow_nan=False),flush=True)
    trajectories={};event_lists={}
    for label,rel in [("loose",1e-4),("medium",1e-5),("tight",1e-6)]:
        y,ev,r=run(a.exe,params,init,a.out/label,"tilt-both",70,256,rel)
        r.update(check_wave(p,y,True));trajectories[label]=y;event_lists[label]=ev;report["cases"][label]=r
        if label=="tight":
            r["independent"]=independent(p,y,ev,28,32,True)
            assert y["angle_deg"][-1]==0 and 0<y["loss_ml"][-1]<max(y["loss_ml"])
        r["peak_loss_ml"]=float(max(y["loss_ml"]))
        mask=(y["time_s"]>=35)&(y["time_s"]<=40)
        r["upright_mean"]={"MAP_mmHg":float(y["P0"][mask].mean()),"HR_signal_bpm":float(y["hr"][mask].mean()),"CO_L_min":float((y["I0"][mask][-1]-y["I0"][mask][0])/5*.06)}
        print("EON_CASE "+json.dumps({label:r},allow_nan=False),flush=True)
    ab=comparison(trajectories["loose"],trajectories["tight"])
    bc=comparison(trajectories["medium"],trajectories["tight"])
    assert bc["pressure_rms_mmHg"]<ab["pressure_rms_mmHg"] and bc["volume_rms_ml"]<ab["volume_rms_ml"]
    assert bc["pressure_rms_mmHg"]<.15 and bc["volume_rms_ml"]<.1
    report["tolerance_refinement"]={"loose_to_tight":ab,"medium_to_tight":bc}
    # Controller sampling convergence is a distinct physical-time choice,
    # not the adaptive solver tolerance. Compare 256 and 512 Hz at same tol.
    y,ev,r=run(a.exe,params,init,a.out/"control512","tilt-both",40,512,1e-6)
    r.update(check_wave(p,y,True));report["cases"]["control512"]=r
    report["control_cadence_comparison"]=comparison(y[::2],trajectories["tight"][trajectories["tight"]["time_s"]<=40])
    report["historical_source_strict_status"]=old["strict_volume_tilt_status"]
    (a.out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("EON_FINAL_REPORT "+json.dumps(report,allow_nan=False),flush=True)
if __name__=="__main__":main()
