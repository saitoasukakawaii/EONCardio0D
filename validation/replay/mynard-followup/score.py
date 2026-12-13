"""Cross-check the severe aortic valve using only archived Fig. 4 traces.

Run score.py path/to/native.csv out_dir. No simulation result is used to
select the contraction onset, the two interior landmarks or the length grid.
"""
import csv
import itertools
import sys
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import minimize_scalar

HERE = Path(__file__).resolve().parent
T = .89
STEP = .2/148
ONSET = 1404
LEFT, RIGHT = 1495, 1649


def hill(t):
    return 1/(1+(.269*T/t)**1.32)/(1+(t/(.452*T))**27.4)


PEAK = -minimize_scalar(lambda t: -hill(t), bounds=(0, T),
                        method="bounded", options={"xatol": 1e-13}).fun


def stressed(p, x, onset, scale, q):
    t = (x-onset)*STEP*scale
    e = .08+(3-.08)*hill(t)/PEAK
    return p/(e*(1-4e-9*q))


def reference(amax, length, dp):
    # Continuous linear ramps, restarting DOP853 at every data knot.
    # Integrate the Bernoulli form using B and L, unlike the native kernel.
    y = [[0., 0., 0.]]
    for a, b in zip(dp, dp[1:]):
        def rhs(t, state):
            z, q, _ = state
            p = 1333.22*(a+(b-a)*t/(2*STEP))
            dz = .0002*p*((1-z) if p >= 0 else z)
            area = amax*z
            if area <= 0:
                return dz, 0., q
            bern = 1.06/(2*area**2)
            inert = 1.06*length/area
            return dz, (p-bern*q*abs(q))/inert, q
        sol = solve_ivp(rhs, (0, 2*STEP), y[-1], method="DOP853",
                        atol=1e-11, rtol=1e-10)
        if not sol.success:
            raise ArithmeticError(sol.message)
        y.append(sol.y[:, -1])
    return np.array(y)


def table(path):
    return np.genfromtxt(path, delimiter=",", names=True, dtype=None, encoding="utf8")


def main(src, out):
    out.mkdir(exist_ok=True, parents=True)
    fig = table(HERE.parent/"mynard2012"/"fig4.csv")
    f = fig[fig["case"] == "severe"]
    data = table(src)
    lv = table(HERE/"lv.csv")
    if len(f) != 204 or len(data) != 12*204 or not np.array_equal(lv["pixel"], np.arange(1429,1700,2)):
        raise ValueError("Missing Fig. 4 samples")
    x = f["pixel"]
    i, j = x.searchsorted([LEFT, RIGHT])
    p = lv["p_lv_mmHg"][i:j+1]
    window = x[i:j+1]
    xs = window[[0,-1]]
    with (out/"metrics.csv").open("w", newline="") as fp, (out/"profile.csv").open("w", newline="") as sweep:
        rows = csv.writer(fp, lineterminator="\n")
        rows.writerow("mst length_cm nmae_pct max_dz max_dq max_dV max_dq_grid peak_q av_drop lv_drop inferred_mst inferred_min inferred_max path_rmse_ml".split())
        points = csv.writer(sweep, lineterminator="\n")
        points.writerow("mst pixel t_s lv_pressure eon_q eon_area observed_area av_drop lv_drop".split())
        for length in (.5, 1., 2.):
            base = None
            for mst in (.15, .10):
                run = data[(data["mst"]==mst) & (data["length_cm"]==length)]
                values = []
                for n in (64, 128):
                    r = run[run["n"] == n]
                    if not np.array_equal(r["pixel"], x):
                        raise ValueError("Incomplete simulation")
                    values.append(np.column_stack([r[k] for k in ("zeta", "q_ml_s", "volume_ml")]))
                y = values[-1]
                amax = 6.8*mst
                if not np.allclose(amax*y[:,0], r["area_cm2"], rtol=0, atol=1e-12):
                    raise ValueError("Area mismatch")
                if base is None:
                    base = y
                elif not np.allclose(base, y*[1,1.5,1.5], rtol=0, atol=1e-8):
                    raise ValueError("Area scaling failed")
                err = abs(y-reference(amax,length,f["dp_mmHg"])).max(axis=0)
                grid = abs(y-values[0]).max(axis=0)
                if not (np.all(err < [1e-5,.01,.001]) and np.all(grid < [1e-5,.01,.001])):
                    raise ArithmeticError((length, mst, err, grid))
                nmae = np.mean(abs(r["area_cm2"]-f["area_cm2"]))/amax*100
                q = y[i:j+1,1]
                valve = y[i:j+1,2]-y[i,2]
                v = stressed(p, window, ONSET, 1., q)
                drop = v[0]-v
                rms = np.mean((valve-drop)**2)**.5
                # 81 nuisance scenarios: vary only LV inference at fixed native drive.
                implied = []
                for offset, scale, d1, d2 in itertools.product((-3,0,3), (.99,1,1.01), (-3,0,3), (-3,0,3)):
                    vl, vr = stressed(p[[0,-1]]+np.array([d1,d2])/1.94, xs, ONSET+offset,
                                      scale, q[[0,-1]])
                    implied.append(mst*(vl-vr)/valve[-1])
                vals = [mst,length,nmae,*err,grid[1],max(y[:,1]),valve[-1],drop[-1],
                        mst*drop[-1]/valve[-1],min(implied),max(implied),rms]
                if not np.all(np.isfinite(vals)):
                    raise ValueError("Nonfinite result")
                rows.writerow([format(val,".9g") for val in vals])
                if length == 1:
                    for k, pixel in enumerate(window):
                        vals = [mst,pixel,(pixel-ONSET)*STEP,p[k],q[k],r["area_cm2"][i+k],
                                f["area_cm2"][i+k],valve[k],drop[k]]
                        points.writerow([format(val,".9g") for val in vals])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
