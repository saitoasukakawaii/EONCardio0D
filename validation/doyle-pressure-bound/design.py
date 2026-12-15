"""06I. Local observation designs and matched synthetic noise experiments."""
import hashlib
from itertools import combinations
import json
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import expm
from scipy.optimize import minimize

from dynamics import KEYS, model, orbit, verify_source
from doyle2021 import matrix
from filling_check import integrate
from perturbation import LO, HI, NAMES, decode

# COl repeats SVl at fixed T. PAmean is a linear combination of PAs and PAd.
KEEP = [0, 1, 3, 4, 6, 7]
BASE = [KEYS[i] for i in KEEP]
EXTRA = ["LVEDP", "Qpv_open", "Pp_open", "Pp_end", "Pv_open", "duration_d", "LV_open"]
SEED = 6109


def observe(z):
    x, filling = decode(z)
    values, start = orbit(x, 5., filling)
    p = model(x, filling)
    rpv, cd, d = filling
    end = expm(matrix(p, False)*(d*p["T"])) @ np.r_[start, 1.]
    pv, pp = (start[2:]-p["V0"][1:])/p["C"][1:]
    pp_end = (end[3]-p["V0"][2])/p["C"][2]
    return np.r_[values[KEEP], end[0]/cd, (pp-start[0]/cd)/rpv,
                 pp, pp_end, pv, d*p["T"]*60, start[0]/cd]


def independent(z):
    x, filling = decode(z)
    summary, extra = integrate(x, filling, 5000, observations=True)
    return np.r_[summary[KEEP], extra]


def sensitivity(z, h, function=observe):
    return np.column_stack([(np.log(function(z+v))-np.log(function(z-v)))/(2*h)
                            for v in np.eye(7)*h])


def indices(names):
    return list(range(len(BASE))) + [len(BASE)+EXTRA.index(n) for n in names]


def assess(j, names):
    a = j[indices(names)]
    _, s, vt = np.linalg.svd(a, full_matrices=False)
    rank = int(sum(s > 1e-7))
    if rank < 7:
        return dict(rank=rank, smallest=0., sd_at_one_percent=None)
    # Standard deviations of relative parameter shifts at 1% independent log noise.
    sd = np.linalg.norm(vt.T/s, axis=1)*.01
    return dict(rank=rank, smallest=float(s[-1]), sd_at_one_percent=sd.tolist())


def rank_designs(points):
    matrices = []
    for z in points:
        np.testing.assert_allclose(observe(z), independent(z), rtol=1e-6)
        j = sensitivity(z, 1e-5)
        np.testing.assert_allclose(j, sensitivity(z, 5e-6), atol=1e-7, rtol=1e-6)
        np.testing.assert_allclose(j, sensitivity(z, 1e-4, independent), atol=3e-6, rtol=2e-5)
        matrices.append(j)
    rows = []
    for k in range(3):
        for names in combinations(EXTRA, k):
            local = [assess(j, names) for j in matrices]
            rows.append(dict(extra=names, worst=min(item["smallest"] for item in local), local=local))
    return sorted(rows, key=lambda r: -r["worst"])


def load_points(receipt):
    sha, doi = verify_source()
    if (receipt["source_sha256_lf"] != sha or receipt["doi"] != doi
            or receipt["parameters"] != list(NAMES) or receipt["inventory_ml"] != 5000):
        raise ValueError("06H reference mismatch")
    cases = [receipt["solutions"][k] for k in ("linf", "l2")] + receipt["profiles"]
    points = np.array([row["relative_changes"] for row in cases])
    if points.shape != (4, 7) or not np.all((LO <= points) & (points <= HI)):
        raise ValueError("invalid 06H coordinates")
    for z, case in zip(points, cases):
        np.testing.assert_allclose(observe(z)[:6], [case["replay"]["values"][k] for k in BASE],
                                   atol=1e-10, rtol=1e-8)
    return points


def refit(log_data, names, *, penalty=0.):
    if not np.isfinite(penalty) or penalty < 0:
        raise ValueError("invalid ridge weight")
    keep = indices(names)
    def residual(z):
        return np.log(observe(z)[keep])-log_data[keep]

    attempts = []
    for seed in (np.zeros(7), np.array([.02, .03, -.05, -.04, .10, -.12, -.06])):
        fit = minimize(lambda x: np.sum(residual(x)**2)+penalty*(x @ x), seed, method="SLSQP",
                       bounds=list(zip(LO, HI)), options={"maxiter": 250, "ftol": 1e-12})
        if not fit.success:
            raise ArithmeticError((names, fit.message))
        attempts.append(fit)
    best = min(attempts, key=lambda f: f.fun)
    return best.x, float(max(abs(attempts[0].x-attempts[1].x)))


def simulate(z, names, noise, sigma):
    center = np.log(independent(z))
    estimates, gaps = zip(*(refit(center+sigma*eps, names) for eps in noise))
    estimates = np.asarray(estimates)
    errors = estimates-z
    hits = np.minimum(HI-estimates, estimates-LO) < 1e-6
    return dict(extra=names, sigma=sigma, estimates=estimates.tolist(),
                start_gaps=list(gaps), median_start_gap=float(np.median(gaps)),
                rms=float(np.sqrt(np.mean(errors**2))),
                per_parameter_rms=np.sqrt(np.mean(errors**2, axis=0)).tolist(),
                bias=errors.mean(axis=0).tolist(),
                bound_hits=int(np.any(hits, axis=1).sum()))


def run(path):
    raw = path.read_bytes()
    points = load_points(json.loads(raw))
    rows = rank_designs(points)
    single, pair = [next(r["extra"] for r in rows if len(r["extra"]) == k) for k in (1, 2)]
    noise = np.random.default_rng(SEED).standard_normal((20, len(BASE)+len(EXTRA)))
    trials = [simulate(points[0], names, noise, sigma)
              for sigma in (.005, .02) for names in ((), ("Qpv_open",), single, pair)]
    return dict(schema_version=1, paper_requalified=False, scope="synthetic_design_only",
                receipt_sha256=hashlib.sha256(raw).hexdigest(), parameters=NAMES,
                point_order=["linf", "l2", "profile_minus", "profile_plus"],
                points=points.tolist(), base=BASE, candidates=EXTRA, rankings=rows,
                seed=SEED, noise=noise.tolist(), trials=trials)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2, allow_nan=False))
