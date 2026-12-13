"""Independent volume-only BE reference. No calls into EON except executable.
Synthetic gains and pump coefficients, not a source-exact physiological fit.
"""
import argparse,csv,json,subprocess
from pathlib import Path
import numpy as np
from scipy.optimize import root
D=.002
N=6000
names=["LV","SA","SV","RV","PA","PV"]
links=["AV","SYS","TV","PUL","LUNG","MV"]
initial=np.array([136.91132009709173,914.7740355065199,3207.3420590504875,122.66117188973718,157.66657507044982,610.6448383857138])
base=np.array([70.,1.,1.,2500.])
tau=np.array([1.2,2.,1.5,4.])
delays=np.array([100,200,200,300])
lower=np.array([45,.5,.5,2100])
upper=np.array([140,2.5,2,2800])
alpha=-np.expm1(-D/tau)
def active(p):
    p=p%1; s,r,f=np.array([.12,.30,.15])*np.sqrt(70/60)
    if p<s or p>s+r+f:return 0.
    if p<=s+r:return .5*(1-np.cos(np.pi*(p-s)/r))
    return .5*(1+np.cos(np.pi*(p-s-r)/f))
def reference(pump,feedback):
    v=initial.copy();qp=0.;phase=0.;ctrl=base.copy();filtered=100.;supply=0.
    targets=[base.copy()];result=[]
    for i in range(1,N+1):
        t0=(i-1)*D;speed=3300 if t0>=6 else 3000;loss=-20 if 2<=t0<4 else 0.
        phase=(phase+D*ctrl[0]/60)%1
        E=1/np.array([9.69,2,100,19.29,3.4,9])
        E[[0,3]]+=ctrl[2]*(np.array([2.5,1/1.3])-E[[0,3]])*active(phase)
        v0=np.array([15.,715,ctrl[3],15,90,490])
        ext=np.array([-4,0,0,-4,-4,-4])
        R=np.array([.006,ctrl[1],.04,.006,.07,.006])
        def fields(x):
            p=E*(x[:6]-v0)+ext
            q=(p-np.roll(p,-1))/R;q[[0,2,3,5]]=np.maximum(0,q[[0,2,3,5]])
            dx=np.roll(q,1)-q;dx[2]+=loss
            if pump:dx[0]-=x[6];dx[1]+=x[6]
            return p,q,dx
        def residual(x):
            p,q,dx=fields(x);f=x[:6]-v-D*dx
            if pump:
                f=np.r_[f,.005*(x[6]-qp)/D+(.12+.0006*abs(x[6]))*x[6]-(p[0]-p[1]+90*(speed/3000)**2)]
            return f
        x0=np.r_[v,qp] if pump else v
        fit=root(residual,x0,tol=1e-10)
        if np.max(abs(residual(fit.x)))>1e-8:raise ValueError("independent BE residual")
        p,q,_=fields(fit.x);v=fit.x[:6];qp=fit.x[6] if pump else 0.
        supply+=D*loss;filtered+=(-np.expm1(-D/.5))*(p[1]-filtered)
        e=100-filtered
        targets.append(np.clip(base+np.array([.8,.012,.012,-5])*e,lower,upper))
        nextc=ctrl.copy()
        if feedback:
            for j in range(4):nextc[j]+=alpha[j]*(targets[max(0,i-1-delays[j])][j]-ctrl[j])
        row=dict(t_s=i*D,phase=phase,hr_used=ctrl[0],R_used=ctrl[1],contract_used=ctrl[2],V0_used=ctrl[3],
            speed_rpm=speed if pump else 0,supply_ml_s=loss,filtered_P=filtered,hr_next=nextc[0],R_next=nextc[1],
            contract_next=nextc[2],V0_next=nextc[3],external_net_ml=supply)
        for j,n in enumerate(names):row["V_"+n]=v[j];row["P_"+n]=p[j]
        for j,n in enumerate(links):row["Q_"+n]=q[j]
        if pump:row["Q_PUMP"]=qp
        result.append(row);ctrl=nextc
    return result
def main():
    p=argparse.ArgumentParser();p.add_argument("--exe",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    reports={}
    for mode in ["fixed","feedback","pump","combined"]:
        path=a.out/(mode+".csv")
        subprocess.run([str(a.exe.resolve()),mode,str(path)],check=True)
        x=np.genfromtxt(path,delimiter=",",names=True)
        ref=reference(mode in ("pump","combined"),mode in ("feedback","combined"))
        if len(x)!=N or any(not np.isfinite(x[k]).all() for k in x.dtype.names):raise ValueError("native output")
        errors={}
        for k in ref[0]:
            y=np.array([r[k] for r in ref]);d=x[k]-y
            if k=="phase":d=(d+.5)%1-.5
            errors[k]=float(np.max(abs(d)))
        if max(errors.values())>1e-5 or max(abs(x["inventory_error_ml"]))>1e-7:
            raise ValueError(str(errors))
        if abs(x["external_net_ml"][-1]+40)>1e-8:raise ValueError("withdrawal ledger")
        if mode in ("feedback","combined"):
            if max(abs(x["hr_used"][:101]-70))>1e-10 or np.ptp(x["hr_next"])<1e-3:raise ValueError("delay or inactive controller")
        reports[mode]={"max_abs_difference":max(errors.values()),"errors":errors,
            "inventory_drift_ml":float(max(abs(x["inventory_error_ml"]))),"HR_range":list(map(float,[x["hr_next"].min(),x["hr_next"].max()])),
            "pump_flow_range_ml_s":list(map(float,[x["Q_PUMP"].min(),x["Q_PUMP"].max()])) if "Q_PUMP" in x.dtype.names else None}
        with (a.out/(mode+"_independent.csv")).open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(ref[0]));w.writeheader();w.writerows(ref)
    # Prospectively separated synthetic pump bench observations.
    # Identify H=H0*(rpm/3000)^2 - R*Q - K*Q*abs(Q).
    train=[(r,q) for r in (2500,3500) for q in (-40,20,100)]
    test=[(3000,q) for q in (-70,0,70,120)]
    def design(rows):return np.array([[(r/3000)**2,-q,-q*abs(q)] for r,q in rows])
    truth=np.array([90.,.12,.0006]);A=design(train);B=design(test)
    fit,_,rank,_=np.linalg.lstsq(A,A@truth,rcond=None)
    if rank!=3 or max(abs(B@fit-B@truth))>1e-9:raise ValueError("pump bench identifiability")
    report={"scope":"synthetic feedback and pump engineering verification; not Ursino/Heldt/device-specific physical validation",
        "cases":reports,"pump_identification":{"train":train,"held_out":test,"rank":int(rank),"fit":fit.tolist(),"held_out_max_mmHg":float(max(abs(B@fit-B@truth)))}}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report,indent=2))
if __name__=="__main__":main()
