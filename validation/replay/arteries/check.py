"""Independent pressure-coordinate replay and Table 3 comparison."""
import csv
import json
import math
from pathlib import Path
import sys
import numpy as np
from scipy.integrate import solve_ivp

# Published model outputs (Table 3), never passed to either solver.
PAPER = {
    "linear": [112.93,68.48,86.22,44.45,61.91,4.64],
    "nominal": [113.79,68.63,86.24,45.16,61.92,4.64],
    "compliant": [108.96,72.69,86.87,36.27,62.38,4.68],
    "stiff": [115.71,66.47,86.04,49.24,61.77,4.63],
    "reflux": [111.73,57.91,78.85,53.82,75.40,5.66],
    "arteriosclerosis": [115.90,66.15,86.01,49.75,61.75,4.63],
}
METRICS = "SBP DBP MAP PP SV CO".split()
# Independent numerical agreement and article agreement are separate tests.
PAPER_LIMIT = np.array([1., 1., 1., 1., 1., .1])
T = np.linspace(0.,30.,30000)
INIT = [71.112,8.88,70.52,67.34,3.33,105.52,13.42,.786,13.40,23.84,11.30,112.76]


def ref(case, original_r6):
    r6=.03376 if original_r6 else .003761
    k = {"compliant":.010, "stiff":.040, "arteriosclerosis":.04025}.get(case,.023)
    scale = .9996 if case=="arteriosclerosis" else 1.47
    def ode(t,x):
        p,q,u,v,r,rv,b,c,d,e,l,lv=x
        tm=t%.8
        a=.5*(1-math.cos(5*math.pi*tm)) if tm<.4 else 0.
        left=50*a+(.10+1.375*a)*lv
        right=24*a+(.03+.328*a)*rv
        g=left-p
        av=(max(0,g)+.05*min(0,g))/(.080+.4*.003751) if case=="reflux" else max(0,g)/.083751
        tv=max(r-right,0)/.003751
        pv=max(right-b,0)/.021251
        mv=max(l-left,0)/.003751
        cn=scale*math.exp(-.023*80 if case=="linear" else -k*p)
        return [(av-q)/cn,(p-.0675*q-u)/.0008251,(q-v)/1.46,(u-v-r)/.0036,
                (v-tv)/20,tv-pv,(pv-c)/.09,(b-r6*c-d)/.0007501,
                (c-e)/2.67,(d-.1013*e-l)/.00308,(e-mv)/46.7,mv-av]
    sol=solve_ivp(ode,(0,30),INIT,t_eval=T,rtol=1e-9,atol=1e-11,method="DOP853")
    if not sol.success:
        raise RuntimeError(sol.message)
    return sol.y.T


def measures(x):
    ans=[]
    for n in range(27,37):  # final ten complete beats
        y=x[(T>=.8*n)&(T<.8*(n+1))]
        p=y[:,0]
        sv=np.ptp(y[:,11])
        ans.append([max(p),min(p),np.mean(p),np.ptp(p),sv,sv*.075])
    return np.mean(ans,axis=0)


def main(out):
    with (out/"summary.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["case","metric","EON","DOP853","target","delta","limit","in_range"])
        for case,goal in PAPER.items():
            for original_r6 in [False,True]:
                label=("source_" if original_r6 else "")+case
                data=np.loadtxt(out/(label+".csv"),delimiter=",",skiprows=1)
                if data.shape!=(30000,13) or not np.all(np.isfinite(data)):
                    raise ValueError(label)
                np.testing.assert_allclose(data[:,0],T,rtol=0,atol=1e-12)
                x=data[:,1:]
                np.testing.assert_allclose(x[0],INIT,rtol=0,atol=1e-10)
                z=ref(case,original_r6)
                error=np.max(np.abs(x-z),axis=0)
                a=measures(x)
                b=measures(z)
                delta=a-goal
                ok=np.abs(delta)<=PAPER_LIMIT
                for line in zip(METRICS,a,b,goal,delta,PAPER_LIMIT,ok):
                    writer.writerow([label,*line])
                print("RESULT",json.dumps(dict(case=label,eon=a.tolist(),ref=b.tolist(),
                      diff=delta.tolist(),passed=int(ok.sum()),peak=error.tolist())),flush=True)
                np.testing.assert_array_less(error,[.1,.8,.1,.8,.1,.1,.1,.8,.1,.8,.1,.1])
                np.testing.assert_allclose(a,b,rtol=0,atol=.04)


if __name__=="__main__":
    main(Path(sys.argv[1]))
