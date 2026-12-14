"""Independent pressure/volume ODE in author Pa, mL, ms coordinates.
No EON imports or output-derived parameters. Exact max valve, not PINN softplus.
"""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp

PA = 133.322
V0 = np.array([104.,130.,1092.,3780.4,93.6])
R = np.array([800.,32000.,150000.,1200.,550.])
def activation(t, peak, transition):
    u = min(t, transition)
    return .5*(1-np.cos(np.pi*u/peak))*np.exp(-max(t-transition,0.)/25.)

def observe(t, v):
    lv, ao, art, vc, la = v
    ev = activation(t,280.,420.)
    ea = activation((t+100.) % 800.,150.,225.)
    p = np.array([ev*400.*(lv-10.)+(1-ev)/.0075*np.expm1(.027*(lv-10.)),
                  (ao-100.)/.0025,(art-900.)/.025,vc-2800.,
                  ea*60.*(la-10.)+(1-ea)*.44/.0075*np.expm1(.05*(la-10.))])
    dp=p-np.roll(p,-1)
    dp[[0,4]]=np.maximum(dp[[0,4]],0.)
    q=dp/R
    return p,q

def rhs(t,v):
    _, q = observe(t,v)
    return np.roll(q,1)-q

def reference():
    v=V0.copy()
    rows=[]
    for beat in range(1,16):
        sol=solve_ivp(rhs,(0.,800.),v,method="DOP853",rtol=2e-11,atol=2e-10,
                      max_step=1.,t_eval=np.arange(1.,801.))
        if not sol.success:
            raise RuntimeError(sol.message)
        v=sol.y[:,-1]
        if beat in (1,15):
            for t,z in zip(sol.t,sol.y.T):
                p,q=observe(t,z)
                rows.append(np.r_[beat,t,z,p/PA,q*1000.])
    return np.array(rows)

def read(path):
    x=np.loadtxt(path,delimiter=",",skiprows=1)
    if x.shape!=(1600,18) or not np.isfinite(x).all():
        raise ValueError(f"Invalid native output: {x.shape}")
    return x

def score(data, ref):
    assert np.array_equal(data[:,:2],ref[:,:2])
    d=np.abs(data[:,2:17]-ref[:,2:])
    return dict(volume_max_ml=float(d[:,:5].max()),
                pressure_max_mmhg=float(d[:,5:10].max()),
                flow_max_ml_s=float(d[:,10:].max()),
                inventory_drift_ml=float(np.abs(data[:,17]).max()))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--coarse",required=True)
    p.add_argument("--fine",required=True)
    p.add_argument("--out",required=True)
    a=p.parse_args()
    dest=Path(a.out)
    dest.mkdir(parents=True,exist_ok=True)
    ref=reference()
    np.savetxt(dest/"independent.csv",ref,delimiter=",",
               header="beat,ms,v_LV,v_AO,v_ART,v_VC,v_LA,p_LV,p_AO,p_ART,p_VC,p_LA,q_AV,q_AOR,q_ARTR,q_VCR,q_MV",comments="")
    coarse,fine=read(a.coarse),read(a.fine)
    scores={"coarse":score(coarse,ref),"fine":score(fine,ref)}
    limits={"volume_max_ml":.03,"pressure_max_mmhg":.03,
            "flow_max_ml_s":.5,"inventory_drift_ml":1e-7}
    # Both runs must independently pass; separate convergence diagnostic.
    passed=all(value<=limits[key] for s in scores.values() for key,value in s.items())
    receipt=dict(source_commit="249c27a294bfcbeb1f2f58e95807d95b7ed783bd",
                 scope="fixed first and fifteenth beats, exact-max valve; not patient/PINN validation",
                 limits=limits,scores=scores,passed=passed)
    (dest/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(receipt,indent=2))
    if not passed: raise SystemExit(1)
if __name__=="__main__":
    main()
