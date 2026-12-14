"""Periodic fixed-point sensitivity with Frechet derivatives and independent FD.
Source baseline: DOI 10.1093/imammb/dqab012. No refitting, no old washout runs.
L, min, mmHg. Relative parameter perturbations; fixed total inventory and period.
"""
import argparse
import copy
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.linalg import expm, expm_frechet

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "literature-refresh" / "doyle2021"))
from doyle2021 import parameters, constitutive, edges, flow, fixed

PARAM = {
    "Ca": ("C", 0), "Cv": ("C", 1), "Cp": ("C", 2),
    "Cld": ("Cd", 0), "Cls": ("Cs", 0),
    "Crd": ("Cd", 1), "Crs": ("Cs", 1),
    **{name: ("R", k) for k, name in enumerate(("Ra", "Rc", "Rv", "Rpa", "Rpv"))},
}

def perturb(p, name, delta):
    q = copy.deepcopy(p)
    key, i = PARAM[name]
    q[key] = q[key].astype(complex if np.iscomplexobj(delta) else float)
    q[key][i] *= 1 + delta
    return q

def augmented(p, s):
    """Linear affine volume equations and exact integrals of Ppa and Pp."""
    c, b = constitutive(p, s)
    n = len(c)
    dtype = np.result_type(c, p["R"])
    L = np.zeros((n, n), dtype=dtype)
    for i, j, r in edges(p, s):
        g = 1 / r
        L[i, i] -= g
        L[j, j] -= g
        L[i, j] += g
        L[j, i] += g
    M = L / c
    A = np.zeros((n+3, n+3), dtype=dtype)
    A[:n, :n] = M
    A[:n, n] = -M @ b
    # A row maps augmented physical volume and affine 1 to pressure.
    def row(weights):
        w = np.asarray(weights, dtype=dtype) / c
        return np.r_[w, -w @ b, 0., 0.]
    w = np.zeros(n, dtype=dtype)
    w[-1] = 1.
    pp = row(w)
    if p["biv"]:
        if s:
            w[-1] = 0.
            w[1] = 1.
    else:
        rv, rpa = p["R"][2:4]
        w[-1] = rv/(rv+rpa)
        w[-2] = rpa/(rv+rpa)
    ppa = row(w)
    A[n+1] = ppa
    A[n+2] = pp
    w = np.zeros(n, dtype=dtype)
    w[0 if s else (2 if p["biv"] else 1)] = 1.
    return A, row(w)

def analytic(p, name=None):
    """Differentiate the constrained periodic orbit, not a frozen initial state."""
    T = p["T"]
    Ad, Pd = augmented(p, False)
    As, Ps = augmented(p, True)
    n = len(Ad)-3
    if name is None:
        dAd, dAs, dPd, dPs = np.zeros_like(Ad), np.zeros_like(As), np.zeros_like(Pd), np.zeros_like(Ps)
    else:
        # Complex-step differentiates only analytic coefficients, not trajectories,
        # the fixed-point solve, extrema, or the matrix exponential.
        eps = 1e-24
        cp = perturb(p, name, 1j*eps)
        ac, pc = augmented(cp, False)
        dAd, dPd = ac.imag/eps, pc.imag/eps
        ac, pc = augmented(cp, True)
        dAs, dPs = ac.imag/eps, pc.imag/eps
    Ed, dEd = expm_frechet(.7*T*Ad, .7*T*dAd)
    Es, dEs = expm_frechet(.3*T*As, .3*T*dAs)
    E, dE = Es@Ed, dEs@Ed + Es@dEd
    M, dM = E[:n,:n], dE[:n,:n]
    f, df = E[:n,n].copy(), dE[:n,n]
    K = np.eye(n)-M
    K[-1,:] = 1.
    f[-1] = 5.
    x = np.linalg.solve(K, f)
    rhs = dM@x+df
    rhs[-1] = 0.
    dx = np.linalg.solve(K, rhs)
    y, dy = np.r_[x,1.,0.,0.], np.r_[dx,0.,0.,0.]
    z, dz = Ed@y, dEd@y+Ed@dy
    end, dend = Es@z, dEs@z+Es@dz
    # Both one-sided boundary values. The independent sampler verifies that
    # the phase-boundary values are the actual sampled extrema for every case.
    def metrics(y, z, end, Pd, Ps):
        sv = z[0]-y[0]
        out = dict(PAs=Ps@z,PAd=Pd@z,Ppa=end[n+1]/T,Pp=end[n+2]/T,
                   COl=sv/T,SVl=sv,LVEDV=z[0])
        if p["biv"]:
            sr=z[1]-y[1]
            out.update(COr=sr/T,SVr=sr,RVEDV=z[1])
        return out
    value = metrics(y,z,end,Pd,Ps)
    derivative = metrics(dy,dz,dend,Pd,Ps)
    derivative["PAs"] += dPs@z
    derivative["PAd"] += dPd@z
    diag = max(abs(dx.sum()),abs(dz[:n].sum()),abs(dend[:n].sum()),
               np.max(abs(dend[:n]-dx)))
    return value, {k:derivative[k]/v for k,v in value.items()}, float(diag)

def independent(p):
    """Explicit branch-flow DOP853 + quadrature states; no Frechet matrices."""
    x, _, _, _ = fixed(p)
    n = len(x)
    y = np.r_[x,0.,0.]
    before = y.copy()
    allpa = []
    minimum_flow = float("inf")
    ed = None
    for s,frac in ((False,.7),(True,.3)):
        def rhs(t,a):
            dv, obs = flow(p,s,a[:n])
            return np.r_[dv,obs[1:3]]
        dt = frac*p["T"]
        sol = solve_ivp(rhs,(0.,dt),y,method="DOP853",
                        rtol=2e-12,atol=2e-14,t_eval=np.linspace(0.,dt,129))
        if not sol.success or not np.isfinite(sol.y).all():
            raise RuntimeError("independent perturbed solution failed")
        obs = np.array([flow(p,s,a[:n])[1] for a in sol.y.T])
        allpa.extend(obs[:,0])
        minimum_flow=min(minimum_flow,float(obs[:,3:].min()))
        y = sol.y[:,-1]
        if not s:
            ed = y.copy()
    assert ed is not None
    assert np.max(abs(y[:n]-x)) < 2e-9
    assert minimum_flow >= -1e-8
    assert np.min(ed[:n]) >= 0 and np.min(y[:n]) >= 0
    ps=flow(p,True,ed[:n])[1][0]
    pd=flow(p,False,ed[:n])[1][0]
    # Guard the extrema assumption; if a parameter perturbation changes the
    # maximizing/minimizing phase, fail rather than silently score another metric.
    assert abs(max(allpa)-ps) < 1e-7 and abs(min(allpa)-pd) < 1e-7
    T=p["T"]
    sv=ed[0]-before[0]
    out=dict(PAs=max(allpa),PAd=min(allpa),Ppa=y[n]/T,Pp=y[n+1]/T,
             COl=sv/T,SVl=sv,LVEDV=ed[0])
    if p["biv"]:
        sr=ed[1]-before[1]
        out.update(COr=sr/T,SVr=sr,RVEDV=ed[1])
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out", type=Path,required=True)
    a=parser.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    source=json.loads((HERE/"source.json").read_text())
    limits=source["limits"]
    nominal={}
    baseline_error=0.
    for case in ("biv","healthy","failing"):
        p=parameters(case)
        b,_,_=analytic(p)
        ind=independent(p)
        nominal[case]=(p,b,ind)
        baseline_error=max(baseline_error,max(abs(b[k]-ind[k])/abs(b[k]) for k in b))
    rows=[]
    tangent_max=0.
    special={(i["table"],i["output"],i["parameter"]) for i in source["scientific_notation"]}
    for table in source["tables"]:
        case=table["case"]
        p,b,ind=nominal[case]
        for j,name in enumerate(table["parameters"]):
            _,sigma,tangent=analytic(p,name)
            tangent_max=max(tangent_max,tangent)
            steps=(1e-3,1e-4)
            plus=[independent(perturb(p,name,h)) for h in steps]
            minus=[independent(perturb(p,name,-h)) for h in steps]
            fplus=independent(perturb(p,name,1e-5))
            for i,key in enumerate(table["outputs"]):
                paper=table["values"][i][j]
                v=sigma[key]
                cd=[(u[key]-l[key])/(2*h*ind[key]) for u,l,h in zip(plus,minus,steps)]
                fd=(fplus[key]-ind[key])/(1e-5*ind[key])
                fdcoarse=(plus[1][key]-ind[key])/(1e-4*ind[key])
                err=abs(v-paper)
                round_tol=0.00005 if (table["table"],key,name) in special else .005
                rows.append(dict(case=case,table=table["table"],output=key,parameter=name,paper=paper,
                                 frechet=float(v),central_1e3=float(cd[0]),central_1e4=float(cd[1]),
                                 forward_1e4=float(fdcoarse),forward_1e5=float(fd),
                                 central_error=float(abs(v-cd[1])),forward_error=float(abs(v-fd)),
                                 paper_abs_error=float(err),printed_round_match=bool(err<=round_tol+1e-12),
                                 paper_screen=bool(err<=limits["paper_absolute_screen"])))
    assert len(rows)==260
    assert len({(x["case"],x["output"],x["parameter"]) for x in rows})==260
    cdmax=max(x["central_error"] for x in rows)
    fdmax=max(x["forward_error"] for x in rows)
    numeric=bool(np.isfinite([cdmax,fdmax,baseline_error,tangent_max]).all() and
        cdmax<=limits["central_fd"] and fdmax<=limits["forward_fd"] and
        baseline_error<=limits["baseline_match"] and tangent_max<=limits["inventory_tangent_L"])
    with (a.out/"sensitivity.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    per_table={}
    for n in range(3,9):
        selected=[x for x in rows if x["table"]==n]
        per_table[str(n)]=dict(count=len(selected),screen_pass=sum(x["paper_screen"] for x in selected),
            printed_round_match=sum(x["printed_round_match"] for x in selected),
            max_abs_error=max(x["paper_abs_error"] for x in selected))
    receipt=dict(numerical_passed=numeric,source=source["doi"],count=len(rows),limits=limits,
                 max_central_error=cdmax,max_forward_error=fdmax,max_baseline_relative_error=float(baseline_error),
                 max_inventory_and_cycle_tangent_residual_L=tangent_max,
                 paper_screen_pass=sum(x["paper_screen"] for x in rows),
                 printed_round_match=sum(x["printed_round_match"] for x in rows),
                 per_table=per_table,largest_misses=sorted(rows,key=lambda x:x["paper_abs_error"],reverse=True)[:10],
                 scope="fixed 5-L periodic orbit; analytic coefficient complex-step + Frechet; independent branch-flow DOP853 FD; not production or patient validation")
    (a.out/"receipt.json").write_text(json.dumps(receipt,indent=2,allow_nan=False)+"\n")
    print(json.dumps(receipt,indent=2,allow_nan=False))
    if not numeric:
        raise SystemExit(1)
if __name__=="__main__":
    main()
