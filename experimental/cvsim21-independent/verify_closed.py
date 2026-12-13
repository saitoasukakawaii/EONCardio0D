"""Independent full 70-second closed-loop reference.

No native clock, effector, pressure, flow or volume trajectory is used in
time integration. The original C queue supplies live feedback from the
reference's own accepted pressures. Python independently schedules the NEW
continuous timing policy. The previous C++ waveform is used only for scoring.
"""
import argparse,ctypes,hashlib,json,math,subprocess,sys
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"experimental/cvsim21-events"))
from verify import fields,force,read,cols,comparison,PKEY,VKEY,QKEY,VEN
PIN="8ae91dd5e2626c3a08075fc719db1045a596757c"
EPS=2e-12
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def blob(path):
    b=path.read_bytes()
    return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
class CFeedback:
    def __init__(self,library,p):
        self.lib=ctypes.CDLL(str(library.resolve()))
        arr=np.ctypeslib.ndpointer(dtype=np.float64,ndim=1,flags="C_CONTIGUOUS")
        self.lib.init_controller.argtypes=[arr];self.lib.init_controller.restype=ctypes.c_int
        self.lib.update_controller.argtypes=[ctypes.c_double,ctypes.c_double,arr,arr]
        self.lib.update_controller.restype=ctypes.c_int
        assert self.lib.init_controller(np.ascontiguousarray(p))==0
    def update(self,t,h,pressure,th,offset):
        inp=np.r_[pressure[0],pressure[15],th,offset,pressure[VEN]]
        out=np.zeros(15)
        assert self.lib.update_controller(t,h,inp,out)==0
        assert out[0]>0 and min(out[1:7])>0
        return out
def integrate(p,initial,lib,hz=256,seconds=70):
    cb=CFeedback(lib,p)
    T=60/p[90];sqrtT=math.sqrt(T)
    t=0.;phase=0.;atr=0.;vent=None
    ta=p[119]*sqrtT;tv=p[120]*sqrtT
    pending=(p[118]*sqrtT,tv)
    latched=np.array([p[46],p[52]])
    command=latched.copy();hr=p[90]
    e=p[[53,55,57,59,77,78,79,80]].copy()
    v=initial.copy();inventory=float(v.sum())
    rows=[];events=[]
    max_mass=max_jump=max_remap=0.;nfev=0;segments=0
    def state():
        return atr,0. if vent is None else vent,ta,tv,*latched,vent is not None
    def sample(t):
        pressure,q,_=fields(p,v,t,state(),e,True)
        _,_,_,loss=force(p,t,True)
        return np.r_[t,hr,phase,loss,pressure,v,q,e]
    rows.append(sample(0))
    for k in range(1,hz*seconds+1):
        goal=k/hz
        while t<goal:
            # Compute absolute event candidates from the physical-time
            # integral, rather than the native stepper or a waveform shift.
            av=math.inf if pending is None else pending[0]
            candidate=t+max(0.,1-phase)*60/hr
            aa=max(candidate,atr+1.5*ta)
            if pending is not None:aa=max(aa,av)
            stop=min(goal,av,aa)
            # Split on changes of the two analytical pulse pieces and tilt
            # forcing, even though both are continuous at those points.
            knots=[atr+ta,atr+1.5*ta,10.,14.,44.,48.]
            if vent is not None:knots += [vent+tv,vent+1.5*tv]
            stop=min([stop]+[x for x in knots if x>t+EPS])
            if stop<=t:raise RuntimeError("Nonincreasing reference boundary")
            old=state()
            def rhs(s,x):return fields(p,x,s,old,e,True)[2]
            sol=solve_ivp(rhs,(t,stop),v,method="DOP853",rtol=2e-11,atol=2e-12,max_step=.002)
            assert sol.success
            nfev+=sol.nfev;segments+=1;v=sol.y[:,-1]
            phase=min(1.,phase+(stop-t)*hr/60);t=stop
            fire_v=av<=stop+EPS
            fire_a=aa<=stop+EPS
            if fire_v or fire_a:
                before=fields(p,v,t,old,e,True)[0]
                if fire_v:
                    assert pending is not None
                    if vent is not None:assert t>=vent+1.5*tv-EPS
                    vent=t;tv=pending[1];latched=command.copy();pending=None
                    events.append((t,0))
                if fire_a:
                    assert pending is None and phase>=1-1e-9
                    rr=t-atr;assert rr>=1.5*ta-EPS
                    scale=math.sqrt(rr);atr=t;ta=p[119]*scale
                    planned=t+p[118]*scale
                    if vent is not None:planned=max(planned,vent+1.5*tv)
                    pending=(planned,p[120]*scale);phase=0.
                    events.append((t,1))
                after=fields(p,v,t,state(),e,True)[0]
                max_jump=max(max_jump,float(np.max(abs(after-before))))
        pressure=fields(p,v,goal,state(),e,True)[0]
        th,_,_,loss=force(p,goal,True)
        # The independent tilt pressure gives the exact source carotid
        # offset: the two are proportional to the same gravity term.
        offset=p[14]*(th-p[31])/(-3.5/.738*math.sin(math.pi/3))
        update=cb.update(goal,1/hz,pressure,th,offset)
        hr=update[0];command=update[1:3].copy();e=update[3:11].copy()
        after=fields(p,v,goal,state(),e,True)[0]
        max_remap=max(max_remap,float(np.max(abs(after[VEN]-update[11:15]))))
        max_mass=max(max_mass,abs(float(v.sum())+loss-inventory))
        assert v.min()>0
        rows.append(sample(goal))
        if k%(10*hz)==0:print("REFERENCE_SECONDS",k//hz,flush=True)
    assert max_mass<1e-7 and max_jump<1e-7 and max_remap<1e-8
    return np.array(rows),np.array(events),dict(rhs_evaluations=nfev,segments=segments,
        max_inventory_error_ml=max_mass,max_event_pressure_jump_mmHg=max_jump,max_venous_remap_error_mmHg=max_remap)
def main():
    ap=argparse.ArgumentParser()
    for k in ("library","archive","native","source","out"):ap.add_argument("--"+k,type=Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    receipt=json.loads((ROOT/"docs/validation-next-cvsim21-events-receipt.json").read_text())
    for path,expected in receipt["dependencies"].items():
        assert blob(ROOT/path)==expected,"Stale event solver: "+path
    assert subprocess.check_output(["git","-C",str(a.source),"rev-parse","HEAD"],text=True).strip()==PIN
    old=json.loads((ROOT/"experimental/cvsim21/receipt.json").read_text())["report"]
    assert old["strict_volume_tilt_status"]=="FAILED_ALL_FIVE_RESOLUTIONS"
    params=a.archive/"parameters.txt";init=a.archive/"initial.txt"
    assert sha(params)==old["parameter_sha256"] and sha(init)==old["initial_sha256"]
    p=np.loadtxt(params)[:,1];source_init=np.loadtxt(init)
    # Same author initial volumes, independently reconstructed pressure law.
    v=source_init[:,1];T=60/p[90];s=math.sqrt(T)
    e=p[[53,55,57,59,77,78,79,80]]
    initial_p=fields(p,v,0,(0.,0.,p[119]*s,p[120]*s,p[46],p[52],False),e,True)[0]
    np.testing.assert_allclose(initial_p,source_init[:,0],rtol=0,atol=1e-8)
    native=read(a.native/"tight/waveform.csv");nev=read(a.native/"tight/events.csv")
    native_summary=json.loads((a.native/"tight/summary.json").read_text())
    assert native_summary==receipt["report"]["cases"]["tight"]["summary"]
    assert len(native)==17921
    assert np.max(abs(cols(native,VKEY)[0]-v))<1e-8
    # Predetermined numerical acceptance bounds, distinct from source
    # discrete criterion and without any fit or time/pressure adjustment.
    limits={"pressure_rms_mmHg":.05,"volume_rms_ml":.05,"flow_rms_ml_s":1.5,"hr_rms_bpm":.02,
            "pressure_max_mmHg":1.,"volume_max_ml":.5,"flow_max_ml_s":60.,
            "event_time_max_s":.0005}
    raw,events,meta=integrate(p,v,a.library)
    keys=["time_s","hr","phase","loss_ml",*PKEY,*VKEY,*QKEY,*["R"+str(i) for i in range(4)],*["V0_"+str(i) for i in range(4)]]
    np.savetxt(a.out/"reference.csv",raw,delimiter=",",header=",".join(keys),comments="",fmt="%.17g")
    np.savetxt(a.out/"events.csv",events,delimiter=",",header="time_s,atrial",comments="",fmt="%.17g")
    ref=read(a.out/"reference.csv")
    scores=comparison(native,ref)
    scores.update(pressure_max_mmHg=float(np.max(abs(cols(native,PKEY)-cols(ref,PKEY)))),
        volume_max_ml=float(np.max(abs(cols(native,VKEY)-cols(ref,VKEY)))),
        flow_max_ml_s=float(np.max(abs(cols(native,QKEY)-cols(ref,QKEY)))))
    max_time=0.;counts={}
    for key,flag in [("atrial",1),("ventricular",0)]:
        x=nev[nev[key]>0]["time_s"];y=events[events[:,1]==flag,0]
        assert len(x)==len(y)>0,(key,len(x),len(y))
        max_time=max(max_time,float(np.max(abs(x-y))))
        counts[key]=len(x)
    scores["event_time_max_s"]=max_time
    result={"scope":"Independent full closed-loop NEW continuous policy: Python DOP853 + live original C reflex; no native forcing or clock used for integration",
        "reference_commit":PIN,"parameter_sha256":sha(params),"initial_sha256":sha(init),
        "native_producing_commit":receipt["source_commit"],"native_artifact":receipt["artifact"],
        "source_reflex_sha256":sha(a.source/"cvsim/devel/C/21_comp_backend/sim/reflex.c"),
        "native_wave_sha256":sha(a.native/"tight/waveform.csv"),"native_event_sha256":sha(a.native/"tight/events.csv"),
        "duration_s":70,"samples":len(ref),"events":counts,"scores":scores,"limits":limits,
        "reference":meta,"all_pass":all(scores[k]<=v for k,v in limits.items()),
        "historical_source_strict_status":old["strict_volume_tilt_status"]}
    (a.out/"report.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("EON_INDEPENDENT_REPORT "+json.dumps(result,allow_nan=False),flush=True)
    if not result["all_pass"]:raise SystemExit("Independent closed-loop criterion FAILED")
if __name__=="__main__":main()
