"""Doyle et al. 2021, DOI 10.1093/imammb/dqab012, Tables 1-2.
Full-volume equations 2.4-2.9 and 2.15-2.20; L, min, mmHg.
No pressure diode; valves are switched by phase. No paper parameters fitted.
"""
import numpy as np
from scipy.linalg import expm
from scipy.integrate import solve_ivp, trapezoid
import json, csv
from pathlib import Path

TARGETS={
 'biv':dict(PAs=125,PAd=71,PAmean=87,Ppa=16,Pp=13,COl=5.15,SVl=.0851,LVEDV=.125,COr=5.13,SVr=.0851,RVEDV=.133),
 'healthy':dict(PAs=118,PAd=71,PAmean=85,Ppa=13,Pp=10,COl=4.47,SVl=.0739,LVEDV=.089),
 'failing':dict(PAs=98,PAd=75,PAmean=82,Ppa=16,Pp=13,COl=2.92,SVl=.0378,LVEDV=.188)}

def parameters(case):
    fail=case=='failing'; biv=case=='biv'
    return dict(biv=biv,T=(.78 if fail else 1.)/60,
         R=np.array([1.,21.7 if fail else 15.5,1.4 if fail else 1.,1.5 if fail else .6,1.2]),
         C=np.array([.0018,.025,.00768 if fail else .024]),
         V0=np.array([2.1,1.5,.507]),
         Cd=np.array([.028 if fail else .02]+([.04] if biv else [])),
         Cs=np.array([.007 if fail else .005]+([.0075] if biv else [])),
         bd=np.zeros(2 if biv else 1),bs=np.array([-.5]+([-.1] if biv else [])))

def constitutive(p,s):
    return np.r_[p['Cs' if s else 'Cd'],p['C']], np.r_[p['bs' if s else 'bd'],p['V0']]

def edges(p,s):
    ra,rc,rv,rpa,rpv=p['R']
    if p['biv']:
        # volume ordering LV,RV,a,v,p
        return [(2,3,rc)]+ ([(0,2,ra),(1,4,rpa)] if s else [(3,1,rv),(4,0,rpv)])
    return [(1,2,rc),(2,3,rv+rpa)]+ ([(0,1,ra)] if s else [(3,0,rpv)])

def matrix(p,s):
    c,b=constitutive(p,s); n=len(c); L=np.zeros((n,n))
    for i,j,r in edges(p,s):
        g=1/r;L[i,i]-=g;L[j,j]-=g;L[i,j]+=g;L[j,i]+=g
    M=L/c; f=-M@b
    A=np.zeros((n+1,n+1)); A[:n,:n]=M;A[:n,n]=f
    return A

def fixed(p):
    Ad=matrix(p,False); As=matrix(p,True); n=len(Ad)-1
    Ed=expm(.7*p['T']*Ad); Es=expm(.3*p['T']*As); E=Es@Ed
    M=E[:n,:n]; f=E[:n,n]; K=np.eye(n)-M; K[-1,:]=1.; f=f.copy();f[-1]=5.
    x=np.linalg.solve(K,f); z=Ed@np.r_[x,1.]
    # Spectral radius restricted to volume-conserving perturbations.
    B=np.vstack([np.eye(n-1),-np.ones(n-1)]); restricted=(M@B)[:-1,:]
    return x, z[:-1], float(max(abs(np.linalg.eigvals(restricted)))),E

def flow(p,s,x):
    # Independent explicit flows, not assembled from matrix().
    c,b=constitutive(p,s); P=(x-b)/c; ra,rc,rv,rpa,rpv=p['R']
    if p['biv']:
        l,r,a,v,pu=P; qa=(l-a)/ra if s else 0.; qc=(a-v)/rc
        qv=0. if s else (v-r)/rv; qpa=(r-pu)/rpa if s else 0.; qpv=0. if s else (pu-l)/rpv
        dx=np.array([qpv-qa,qv-qpa,qa-qc,qc-qv,qpa-qpv]); PA=l if s else a; Ppa=r if s else pu
    else:
        l,a,v,pu=P;qa=(l-a)/ra if s else 0.;qc=(a-v)/rc
        qv=qpa=(v-pu)/(rv+rpa); qpv=0. if s else (pu-l)/rpv
        dx=np.array([qpv-qa,qa-qc,qc-qv,qpa-qpv]);PA=l if s else a;Ppa=v-rv*qv
    return dx,np.array([PA,Ppa,pu,qa,qc,qv,qpa,qpv])

def solve(p, samples=1001):
    x,xd,rho,E=fixed(p); T=p['T']; n=len(x)
    # Independent DOP853 trajectory from arbitrary physically admissible volume
    # distribution; 100 beats as in paper, no initial-state fitting.
    init=np.array([.05,.05,2.23,1.9,.77] if p["biv"] else [.05,2.23,1.9,.82])
    u=init.copy()
    for _ in range(100):
        for s,dt in [(False,.7*T),(True,.3*T)]:
            sol=solve_ivp(lambda t,v:flow(p,s,v)[0],(0,dt),u,rtol=1e-10,atol=1e-12,method='DOP853')
            if not sol.success: raise RuntimeError(sol.message)
            if np.min(sol.y)<0: raise RuntimeError("nonphysical transient volume")
            u=sol.y[:,-1]
    indep_error=float(np.max(abs(u-x)))
    t=[]; vv=[]; oo=[]; phase=[]; ind_traj=0.
    for s,dt,initial,offset in [(False,.7*T,x,0),(True,.3*T,xd,.7*T)]:
        A=matrix(p,s); grid=np.linspace(0,dt,samples)
        step=expm(A*(dt/(samples-1))); y=np.r_[initial,1.]; rows=[]
        for _ in grid: rows.append(y[:-1].copy()); y=step@y
        rows=np.array(rows); sol=solve_ivp(lambda t,v:flow(p,s,v)[0],(0,dt),initial,t_eval=grid,rtol=1e-12,atol=1e-14,method='DOP853')
        ind_traj=max(ind_traj,float(abs(rows-sol.y.T).max()));t.extend(grid+offset);vv.extend(rows);oo.extend(flow(p,s,v)[1] for v in rows);phase.extend([int(s)]*samples)
    t=np.array(t);vv=np.array(vv);oo=np.array(oo)
    pa=oo[:,0]; sv=xd[0]-x[0];
    vals=dict(PAs=float(pa.max()),PAd=float(pa.min()),PAmean=float(.3*pa.max()+.7*pa.min()),Ppa=float(trapezoid(oo[:,1],t)/T),Pp=float(trapezoid(oo[:,2],t)/T),COl=float(sv/T),SVl=float(sv),LVEDV=float(xd[0]))
    if p['biv']: vals.update(COr=float((xd[1]-x[1])/T),SVr=float(xd[1]-x[1]),RVEDV=float(xd[1]))
    diag=dict(spectral_radius=rho,initial_100beat_error_L=indep_error,independent_trajectory_max_error_L=ind_traj,volume_drift_L=float(abs(vv.sum(axis=1)-5).max()),cycle_residual_L=float(abs((E@np.r_[x,1])[:-1]-x).max()),minimum_flow_L_min=float(oo[:,3:].min()))
    return vals,diag,t/T,vv,oo,np.array(phase)

if __name__=='__main__':
    out=Path(__file__).parent; report={}
    for case,targets in TARGETS.items():
        vals,diag,t,v,o,s=solve(parameters(case)); rel={k:abs(vals[k]-v)/abs(v) for k,v in targets.items()}
        report[case]={'computed':vals,'paper':targets,'relative_error':rel,'pass_5pct':sum(x<=.05 for x in rel.values()),'count':len(rel),'diagnostics':diag}
        np.savetxt(out/(case+'_waveform.csv'),np.c_[t,s,v,o],delimiter=',',comments='',header='phase,systole,'+('LV,RV,a,v,p,' if case=='biv' else 'LV,a,v,p,')+'PA,Ppa,Pp,Qa,Qc,Qv,Qpa,Qpv')
    print(json.dumps(report,indent=2)); (out/'doyle_results.json').write_text(json.dumps(report,indent=2)+'\n')
