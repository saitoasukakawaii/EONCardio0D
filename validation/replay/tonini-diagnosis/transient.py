"""Resolve Eq. (24) on the first two beats without coupling the norm weight to solver output."""
from pathlib import Path
import csv
import sys
import numpy as np
from scipy.integrate import solve_ivp

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"inverse"))
from verify import f

T = .75
n = 48000
initial = [16,106,71,40,2822.5978639519935/75,26,122,16,13.5,12,0,0,0,0]
names = "V_LA V_LV P_SA P_SC P_SV V_RA V_RV P_PA P_PC P_PV Q_art Q_ven Q_part Q_pven".split()
time = np.linspace(0,2*T,2*n+1)
solution = solve_ivp(f,(0,2*T),initial,t_eval=time,method="LSODA",rtol=1.e-10,atol=1.e-11,max_step=.0005)
if not solution.success or solution.y.shape!=(14,2*n+1):
    raise ValueError(solution.message)
X = solution.y.T
V = np.array([f(t,x) for t,x in zip(time,X)])
peak = lambda y:np.abs(y).max(axis=0)
params = [peak(X[n:]-X[:n+1]),peak(V[n:]-V[:n+1]),peak(X[n:]),peak(V[n:])]
np.savetxt("terms.csv",np.array(params).T,delimiter=",",header="diff,d_diff,base,d_base",comments="")
with open("transient.csv","w") as stream:
    w = csv.writer(stream)
    w.writerow("samples h_us full_eq24 channel linear_eq24 state_only".split())
    # h follows the output grid only. State and derivative suprema for full_eq24
    # always use the same dense grid. No parameter estimation is performed.
    for steps in (1500,3000,6000,12000,24000,48000):
        h = T/steps
        a,b,c,d = params
        ratio = (a+h*b)/(c+h*d)
        y = X[::n//steps]
        diff = y[steps:]-y[:steps+1]
        norm = lambda z:peak(z)+peak(np.diff(z,axis=0))
        linear = norm(diff)/norm(y[steps:])
        if not np.isfinite(linear+ratio).all():
            raise ValueError("non-finite")
        row = [steps,h*1e6,ratio.max(),names[ratio.argmax()],linear.max(),(a/c).max()]
        w.writerow(row)
        print("TRANSIENT",",".join(map(str,row)))
print("VEN_TERMS", *(p[11] for p in params))
