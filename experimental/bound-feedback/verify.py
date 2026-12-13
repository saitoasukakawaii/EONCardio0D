"""Independent 6-volume DOP853 reference with live generic feedback.

No native pressure, clock, controller histories or trajectory drive this
reference. Native data only used at comparison. Synthetic engineering case.
"""
import argparse,csv,json,math,subprocess
from collections import deque
from pathlib import Path
import numpy as np
import yaml
from scipy.integrate import solve_ivp
HERE=Path(__file__).resolve().parent
def run(exe,out,dt):
    p=subprocess.run([str(exe.resolve()),str(HERE/"closed.yaml"),str(out),str(dt)],capture_output=True,text=True)
    if p.returncode:raise RuntimeError(p.stderr)
    y=np.genfromtxt(out/"waveform.csv",delimiter=",",names=True)
    s=json.loads((out/"summary.json").read_text())
    assert len(y)==1201 and s["control_ticks"]==1200 and s["max_inventory_error_ml"]<1e-7
    assert s["max_local_balance_ml"]<1e-8 and s["max_remap_volume_error_ml"]==0
    assert s["max_beat_pressure_jump_mmHg"]<1e-7
    return y,s
def reference():
    cfg=yaml.safe_load((HERE/"closed.yaml").read_text());mods=cfg["network"]["modules"]
    nodes=mods[:6];branches=mods[6:];bindings=cfg["feedback"]["bindings"]
    names=[n["name"] for n in nodes];bn=[b["name"] for b in branches]
    a=np.array([names.index(b["from"]) for b in branches]);b=np.array([names.index(b["to"]) for b in branches])
    M=np.zeros((6,6));M[a,np.arange(6)]=-1;M[b,np.arange(6)]=1
    ep=np.array([n["Ep"] if "Ep" in n else 1/n["C"] for n in nodes])
    ea=np.array([n.get("Ea",0) for n in nodes]);ext=np.array([n.get("Pext",0) for n in nodes])
    zero=np.array([n["V0"] for n in nodes],dtype=float);v=np.array([n["Vinit"] for n in nodes])
    R=np.array([x["R"] for x in branches],dtype=float);diode=np.array([x["type"]=="Valve" for x in branches])
    nominal=60/cfg["network"]["hr"];t=0.;phase=0.;hr=70.;beats=0;dt=.01;applied=np.array([70.,1.,1.,2500.])
    command=applied.copy();target=command.copy();baseline=command.copy();hist=[deque() for _ in bindings]
    def fields(v,p):
        age=(p%1)*nominal
        act=0.
        if .12<=age<=.42:act=(1-math.cos(math.pi*(age-.12)/.3))/2
        elif .42<age<=.57:act=(1+math.cos(math.pi*(age-.42)/.15))/2
        e=ep+ea*act*np.array([applied[2],1,1,1,1,1])
        z=zero.copy();z[2]=applied[3];pressure=ext+e*(v-z)
        r=R.copy();r[1]*=applied[1];q=(pressure[a]-pressure[b])/r
        q[diode]=np.maximum(q[diode],0)
        return pressure,q
    filtered=np.full(4,fields(v,0)[0][1]);observed=filtered.copy();rows=[]
    def save():
        p,q=fields(v,phase);rows.append(np.r_[t,hr,phase,beats,p,v,q,filtered,observed,command,applied])
    save()
    for k in range(1,1201):
        goal=k*dt
        while t<goal-1e-14:
            beat=t+(1-phase)*60/hr;stop=min(goal,beat)
            t0=t;phase0=phase
            def rhs(s,x):return M@fields(x,phase0+(s-t0)*hr/60)[1]
            sol=solve_ivp(rhs,(t,stop),v,method="DOP853",rtol=1e-10,atol=1e-11,max_step=.002)
            assert sol.success;v=sol.y[:,-1];phase+=(stop-t)*hr/60;t=stop
            if abs(stop-beat)<2e-12:
                phase=0.;beats+=1;applied[2]=command[2]
        t=goal;measured=fields(v,phase)[0][1]
        for i,z in enumerate(bindings):
            filtered[i]+=-math.expm1(-dt/z["filter_tau"])*(observed[i]-filtered[i]);observed[i]=measured
            # Integrate delayed left-held target exactly through this interval.
            start=goal-dt
            while hist[i] and hist[i][0][0]<=goal+1e-13:
                when,val=hist[i].popleft();when=max(start,min(goal,when))
                command[i]=target[i]+(command[i]-target[i])*math.exp(-(when-start)/z["tau"])
                target[i]=val;start=when
            command[i]=target[i]+(command[i]-target[i])*math.exp(-(goal-start)/z["tau"])
            new=np.clip(baseline[i]+z["gain"]*(z["setpoint"]-filtered[i]),z["lower"],z["upper"])
            if z["delay"]==0:target[i]=new
            else:hist[i].append((goal+z["delay"],new))
            if i!=2:applied[i]=command[i]
        hr=applied[0];save()
    y=np.array(rows)
    assert np.max(abs(y[:,10:16].sum(axis=1)-y[0,10:16].sum()))<1e-7
    keys=["time_s","hr","phase","beats",*["P_"+n for n in names],*["V_"+n for n in names],*["Q_"+n for n in bn]]
    for k in ("filtered","observed","command","applied"):keys.extend([z["name"]+"_"+k for z in bindings])
    return keys,y,M,names,bn
def score(native,keys,ref,M,names,bn):
    t=native["time_s"];np.testing.assert_allclose(t,ref[:,0],atol=1e-12,rtol=0)
    def compare(prefix):
        k=[x for x in keys if x.startswith(prefix)]
        d=np.column_stack([native[x]-ref[:,keys.index(x)] for x in k])
        return float(np.max(np.sqrt(np.mean(d*d,axis=0))))
    v=np.column_stack([native["V_"+n] for n in names]);I=np.column_stack([native["I_"+b] for b in bn])
    ledger=float(np.max(abs(v-v[0]-(I-I[0])@M.T)))
    assert ledger<1e-7 and np.all(v>0)
    return {"pressure_rms_mmHg":compare("P_"),"volume_rms_ml":compare("V_"),"flow_rms_ml_s":compare("Q_"),
        "hr_rms_bpm":float(np.sqrt(np.mean((native["hr"]-ref[:,1])**2))),"incidence_error_ml":ledger}
def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    keys,ref,M,names,bn=reference()
    np.savetxt(a.out/"independent.csv",ref,delimiter=",",header=",".join(keys),comments="")
    report={"scope":"Named generic first-order feedback; synthetic six-compartment model, no clinical or paper acceptance","cases":{}}
    for label,dt in (("coarse",.001),("fine",.0005)):
        y,s=run(a.exe,a.out/label,dt);z=score(y,keys,ref,M,names,bn)
        assert np.ptp(y["hr"])>1 and np.ptp(y["vascular_applied"])>.01 and np.ptp(y["venous_applied"])>1
        assert np.ptp(y["inotropy_applied"])>.01
        report["cases"][label]={"summary":s,"scores":z}
        print("EON_BOUND_CASE "+json.dumps({label:report["cases"][label]}),flush=True)
    c=report["cases"]["coarse"]["scores"];f=report["cases"]["fine"]["scores"]
    assert f["pressure_rms_mmHg"]<c["pressure_rms_mmHg"] and f["volume_rms_ml"]<c["volume_rms_ml"]
    limits={"pressure_rms_mmHg":1.5,"volume_rms_ml":1.5,"flow_rms_ml_s":30.,"hr_rms_bpm":.5}
    assert all(f[k]<=v for k,v in limits.items()),f
    report["limits"]=limits
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_BOUND_REPORT "+json.dumps(report),flush=True)
if __name__=="__main__":main()
