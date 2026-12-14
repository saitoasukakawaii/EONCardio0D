"""Independent transcribed continuous ODE, not an import of EON or ModularCirc."""
import argparse
import json
import pathlib
import subprocess
import numpy as np
from scipy.integrate import solve_ivp

NODES = "LV SAS SAT SVN RA RV PAS PAT PVN LA".split()
EDGES = "AO SAS_OUT SAT_OUT SVN_OUT TI PO PAS_OUT PAT_OUT PVN_OUT MI".split()
C = np.array([1, .08, 1.6, 20.5, 1, 1, .18, 3.8, 20.5, 1])
R = np.array([0, .003, 1.07, .075, 0, 0, .002, .31, .006, 0])
L = np.array([0, .000062, .0017, 0, 0, 0, .000052, .0017, 0, 0])
CQ = np.array([350, 0, 0, 0, 400, 350, 0, 0, 0, 400])
INERTIAL = np.flatnonzero(L)
RESISTIVE = (R > 0) & (L == 0)
DIODE = CQ > 0
# Author default chamber order LV, RA, RV, LA. Author time_shift is +delay.
CH = [0, 4, 5, 9]
PAS = np.array([1.7, .5, .67, .5])
ACT = np.array([2.5, .25, 1.15, .25])
V0 = np.array([5, 4, 10, 4])
X0 = np.r_[[80, 8, 160, 145, 55, 65, 5, 110, 50, 122], [80]*4]
TIME = np.linspace(0, 2, 1001)
LIMITS = {"volume": 0.002, "pressure": 0.002, "flow": 0.05, "inventory": 1e-7}
HEADER = ["t"] + ["V_"+s for s in NODES] + ["P_"+s for s in NODES] + ["Q_"+s for s in EDGES]

def observables(t, x):
    v = x[:10]
    p = v/C
    # Direct author-style atrial pulse, not the production rise/fall implementation.
    phase = t % 1.
    vent = (0.5*(1-np.cos(np.pi*phase/.3)) if phase < .3 else
            0.5*(1+np.cos(np.pi*(phase-.3)/.15)) if phase < .45 else 0.)
    age = (phase+.08) % 1.
    atr = 0.5*(1-np.cos(2*np.pi*age/.09)) if age < .09 else 0.
    a = np.array([vent, atr, vent, atr])
    z = v[CH] - V0
    p[CH] = a*ACT*z+(1-a)*PAS*np.expm1(.01*z)
    dp = p-np.roll(p,-1)
    q = np.zeros(10)
    q[DIODE] = CQ[DIODE]*np.sqrt(np.maximum(dp[DIODE],0))
    q[RESISTIVE] = dp[RESISTIVE]/R[RESISTIVE]
    q[INERTIAL] = x[10:]
    return p,q,dp

def rhs(t,x):
    p,q,dp = observables(t,x)
    return np.r_[np.roll(q,1)-q, (dp[INERTIAL]-R[INERTIAL]*q[INERTIAL])/L[INERTIAL]]

def reference(method):
    s = solve_ivp(rhs,(0,2),X0,method=method,rtol=2e-8,atol=1e-9,t_eval=TIME)
    if not s.success or s.y.shape != (14,1001):
        raise RuntimeError(s.message)
    p,q = zip(*(observables(t,x)[:2] for t,x in zip(s.t,s.y.T)))
    return np.c_[s.t,s.y[:10].T,p,q]

def errors(a,b):
    if a.shape != (1001,31) or b.shape != a.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("invalid trajectory")
    if not np.allclose(a[:,0],TIME,atol=1e-12,rtol=0) or not np.allclose(b[:,0],TIME,atol=1e-12,rtol=0):
        raise ValueError("time grid mismatch")
    if np.min(a[:,1:11]) < -1e-9:
        raise ValueError("negative physical volume")
    return {"volume": float(np.max(np.abs(a[:,1:11]-b[:,1:11]))),
            "pressure": float(np.max(np.abs(a[:,11:21]-b[:,11:21]))),
            "flow": float(np.max(np.abs(a[:,21:]-b[:,21:]))),
            "inventory": float(np.max(np.abs(a[:,1:11].sum(axis=1)-800.)))}

def passed(e):
    return all(e[k] <= LIMITS[k] for k in LIMITS)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--exe",type=pathlib.Path,required=True)
    parser.add_argument("--out",type=pathlib.Path,required=True)
    a=parser.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    ref=reference("Radau")
    other=reference("LSODA")
    for label,data in [("radau",ref),("lsoda",other)]:
        np.savetxt(a.out/(label+".csv"),data,delimiter=",",header=",".join(HEADER),comments="")
    report={"scope":"SOURCE_DERIVED_FULL_LOOP_SYNTHETIC_INITIAL", "limits":LIMITS,
            "reference_crosscheck":errors(other,ref), "cases":[]}
    ok=passed(report["reference_crosscheck"])
    for n in (100000,200000):
        path=a.out/f"native_{n}.csv"
        case={"steps_per_second":n}
        report["cases"].append(case)
        try:
            with path.open("w",encoding="utf-8",newline="") as out, (a.out/f"native_{n}.log").open("w",encoding="utf-8") as err:
                subprocess.run([str(a.exe.resolve()),str(pathlib.Path(__file__).with_name("baseline.yaml").resolve()),str(n)],stdout=out,stderr=err,check=True,timeout=120)
            with path.open(encoding="utf-8") as f:
                if f.readline().strip().split(",") != HEADER:
                    raise ValueError("unexpected native columns")
            case["errors"]=errors(np.loadtxt(path,delimiter=",",skiprows=1),ref)
            case["passed"]=passed(case["errors"])
        except (OSError,subprocess.SubprocessError,ValueError) as e:
            case.update(passed=False,error=str(e))
        ok=ok and case["passed"]
    report["passed"]=bool(ok)
    (a.out/"receipt.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 0 if ok else 2

if __name__=="__main__":
    raise SystemExit(main())
