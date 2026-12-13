"""Independent pressure-based integration of Tonini et al., Eq. 18.

Read the inventory from the tested run. No EON code or input parsing is shared.
"""
from math import atan, cos, exp, log, pi
import csv
import json
import numpy as np
from scipy.integrate import solve_ivp


def pressure(t, v, v0, e0, ea, phase, tc, tr):
    u = (t/.75-phase) % 1
    if u < tc:
        e = .5*(1-cos(pi*u/tc))
    elif u < tc+tr:
        e = .5*(1+cos(pi*(u-tc)/tr))
    else:
        e = 0.
    return (v-v0)*(e0+ea*e)


def valve(dp):
    r = log(.0063)+(.5-atan(100*pi*dp)/pi)*log(94168/.0063)
    return dp/exp(r)


def f(t, y):
    la,lv,sa,sc,sv,ra,rv,pa,pc,pv,a,b,c,d = y
    pla=pressure(t,la,2.31,.27,.38,.75,.1,.8)
    plv=pressure(t,lv,3.54,.069,2.7,0,.265,.4)
    pra=pressure(t,ra,3.54,.20,.13,.8,.1,.7)
    prv=pressure(t,rv,8.41,.041,.43,0,.3,.4)
    mv,av,tv,pu=valve(pla-plv),valve(plv-sa),valve(pra-prv),valve(prv-pa)
    sys=(sc-sv)/.022
    lung=(pc-pv)*(1/.018+1/.35)
    return [d-mv,mv-av,(av-a)/1.33,(a-sys)/.28,(sys-b)/75,
            b-tv,tv-pu,(pu-c)/6,(c-lung)/(5.78+.049),(lung-d)/13.18,
            (sa-sc-.59*a)/.00021,(sv-pra-.36*b)/.000021,
            (pa-pc-.071*c)/.000021,(pv-pla-.038*d)/.000021]


def main():
    labels = "V_LA V_LV P_SA P_SC P_SV V_RA V_RV P_PA P_PC P_PV Q_art Q_ven Q_part Q_pven".split()
    with open("out/fine.csv") as file:
        rows=[r for r in csv.DictReader(file) if r["beat"]=="25"]
    inventory=sum(float(v) for k,v in rows[0].items() if k.startswith("V_"))
    sv0=inventory-(16+106+94.43+11.2+26+122+96+78.6915+158.16)
    start=[16,106,71,40,sv0/75,26,122,16,13.5,12,0,0,0,0]
    t=18+np.array([float(r["phase"]) for r in rows])
    ref=solve_ivp(f,[0,18.75],start,t_eval=t,method="LSODA",rtol=2e-9,atol=1e-10,max_step=.003)
    if not ref.success or ref.y.shape!=(14,6000):
        raise ValueError(ref.message)
    np.savetxt("out/independent.csv",np.column_stack((t-18,ref.y.T)),delimiter=",",
               header="phase,"+",".join(labels),comments="")
    native=np.array([[float(r[k]) for k in labels] for r in rows])
    err=np.abs(native-ref.y.T)
    mae=dict(zip(labels,err.mean(axis=0).tolist()))
    print("INDEPENDENT",json.dumps(mae))
    if any(not (v < (1. if k.startswith("Q_") else .15)) for k,v in mae.items()):
        raise ValueError("end-beat comparison out of tolerance")


if __name__ == "__main__":
    main()
