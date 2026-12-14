"""Independent integration of the mean-flow equations; never import or call native code."""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp
from scipy.special import expit

# Table 2, Zenker 2007; Eq.46,49, Curcio 2020. Synthetic initial values and forcing.
LIMITS=np.array([2e-4]*4+[2e-6,2e-4,2e-4,5e-5,5e-5,2e-4,2e-5,2e-4,2e-4])
def reference(case):
    y0=np.array([20.,40.,980.,3520. if case==1 else 4020.,.5,0.,0.])
    scale=.8 if case==1 else 1.
    def observe(y,gain,cvp):
        es,ed,a,v,s,*_=y
        pa=(a-700.)/4.; pv=(v-3100.+400.*s)/111.
        hr=(2.+7.*s)/3.; co=hr*(ed-es)
        cap=(pa-pv)/(.5335+1.6005*s)
        return pa,pv,hr,co,cap,gain*(cvp-pv)
    def integrate(start,end,y,gain,cvp,flow):
        def rhs(t,x):
            es,ed,_,_,s,*_=x
            pa,pv,hr,co,cap,refill=observe(x,gain,cvp)
            work=scale*(25.9+77.9*s); ped=2.03*np.expm1(.066*(ed-7.14))
            e=7.14 if pa<=ped else max(7.14,ed-work*(ed-7.14)/(pa-ped))
            # Algebraically independent expression from the corrected Eq. 11.
            p_es=2.03*np.expm1(.066*(es-7.14))
            if pv>p_es:
                a=2.03/(2.03+pv); duration=1/hr-4/15
                f=es-np.log(a*np.exp(.066*(es-7.14))+(1-a*np.exp(.066*(es-7.14)))*np.exp(-.066*(pv+2.03)*duration/.0025))/.066
            else: f=es
            return [hr*(e-es),hr*(f-ed),co-cap,cap-co+flow+refill,(expit(-.1838*(pa-70))-s)/20,flow+refill,refill]
        sol=solve_ivp(rhs,(start,end),y,method='DOP853',rtol=2e-12,atol=2e-12,max_step=.25,t_eval=np.arange(start,end+1))
        if not sol.success: raise RuntimeError(sol.message)
        return sol.y.T
    a=integrate(0,100,y0,0,0,0)
    cvp=observe(a[-1],0,0)[1]; gain=1.5 if case==3 else 0.
    b=integrate(100,150,a[-1],gain,cvp,-5. if case>=2 else 0.)
    c=integrate(150,300,b[-1],gain,cvp,0.)
    states=np.vstack((a[:-1],b[:-1],c)); rows=[]
    for t,x in enumerate(states):
        pa,pv,hr,co,cap,refill=observe(x,gain if t>=100 else 0,cvp)
        rows.append(np.r_[case,t,x,pa,pv,hr*60,co*.06,cap,refill])
    return np.array(rows)

def check(x,ref):
    if x.shape!=ref.shape or not np.isfinite(x).all() or not np.array_equal(x[:,:2],ref[:,:2]): raise ValueError('invalid coordinates/data')
    err=np.max(np.abs(x[:,2:]-ref[:,2:]),axis=0)
    inventory=max(float(np.max(np.abs(z[:,4]+z[:,5]-z[0,4]-z[0,5]-z[:,7]))) for z in np.split(x,4))
    ledger=max(float(np.max(np.abs(z[:,7]-z[:,8]+(np.clip(z[:,1]-100,0,50)*5 if i>=2 else 0)))) for i,z in enumerate(np.split(x,4)))
    return dict(max_error=err.tolist(),inventory_max_ml=inventory,external_ledger_max_ml=ledger,passed=bool(np.all(err<=LIMITS) and inventory<1e-8 and ledger<1e-8))

def main():
    p=argparse.ArgumentParser(); p.add_argument('coarse',type=Path);p.add_argument('fine',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    ref=np.vstack([reference(c) for c in range(4)])
    x,y=[np.loadtxt(f,delimiter=',',skiprows=1) for f in (a.coarse,a.fine)]
    c,f=check(x,ref),check(y,ref)
    # A passive RC connection must dissipate the pressure difference, not amplify it.
    z=(1/4+1/111)/.5335
    sign_audit=dict(rate_physical=-z,rate_literal_zenker=+z,scope='fixed passive RC limit, no pump')
    # At 300 s compare signed external refill branch against no-refill volume loss.
    final_refill=y[-1,8]; final_without=y[902,8]
    report=dict(scope='Zenker table parameters + Curcio signed volume balance; synthetic fixtures only',columns='ES ED Va Vv S external refill Pa Pv HR CO cap refill_flow'.split(),limits=LIMITS.tolist(),coarse=c,fine=f,sign_audit=sign_audit,final_refill_ml=float(final_refill),passed=bool(c['passed'] and f['passed'] and final_refill>0 and abs(final_without)<1e-10))
    a.out.mkdir(parents=True,exist_ok=True)
    np.savetxt(a.out/'reference.csv',ref,delimiter=',',header='case,t,ES,ED,Va,Vv,S,external,refill,Pa,Pv,HR,CO,cap,refill_flow',comments='')
    (a.out/'receipt.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2))
    if not report['passed']: raise SystemExit(1)
if __name__=='__main__': main()
