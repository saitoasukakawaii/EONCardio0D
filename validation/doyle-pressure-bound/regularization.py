"""06J. Matched Tikhonov fits and synthetic uncertainty checks."""
import hashlib
import json
from pathlib import Path
from statistics import NormalDist
import sys

import numpy as np

from design import (BASE, EXTRA, SEED, independent, indices, load_points,
                    refit, sensitivity)
from perturbation import HI, LO, NAMES

SIGMAS = (.005, .02)
SCALES = (.10, .20)
NORMAL = NormalDist()
Z95 = NORMAL.inv_cdf(.975)


def direct_intervals(log_values, sigma):
    """Simultaneous 95% outer intervals in physical units, with LVEDP."""
    if not np.isfinite(sigma) or sigma <= 0:
        raise ValueError("positive log SD required")
    keys = ["PAs", "Ppa", "Pp", "SVl", "LVEDV", "LVEDP"]
    selected = log_values[..., [(BASE+EXTRA).index(k) for k in keys]]
    radius = NORMAL.inv_cdf(1-.05/(2*len(keys)))*sigma
    def endpoint(sign):
        pas, ppa, pp, sv, edv, edp = np.moveaxis(
            np.exp(selected + sign*radius*np.array([-1, 1, -1, -1, 1, -1])), -1, 0)
        # Ppa - Pp isolates Rpa. The fixed series split is Rpa/R = 15/29.
        drop = ppa-pp
        if sign < 0:
            drop = np.maximum(0., drop)
        return np.stack([(edv+.5)/pas, (29/15)*.013*drop/sv, edv/edp], axis=-1)
    low, high = endpoint(-1), endpoint(1)
    if not np.all(low <= high):
        raise ValueError("pressure intervals incompatible with forward flow")
    return low, high


def local_sd(j, sigma, scale):
    """Unconstrained linearized Gaussian spread. None for improper flat cases."""
    if scale is None and np.linalg.matrix_rank(j, tol=1e-7) < j.shape[1]:
        return None
    a = j/sigma
    if scale is not None:
        a = np.vstack([a, np.eye(j.shape[1])/scale])
    _, s, vt = np.linalg.svd(a, full_matrices=False)
    return np.linalg.norm(vt.T/s, axis=1)


def summarize(estimates, truth, names, sigma, scale):
    if (estimates.shape != (20, 7) or
            not np.all((LO <= estimates) & (estimates <= HI))):
        raise ValueError("invalid estimates")
    errors = estimates-truth
    hits = np.minimum(HI-estimates, estimates-LO) < 1e-6
    summary = dict(extra=names, sigma=sigma, scale=scale, estimates=estimates.tolist(),
                   rms=float(np.sqrt(np.mean(errors**2))),
                   bias=errors.mean(axis=0).tolist(),
                   parameter_rms=np.sqrt(np.mean(errors**2, axis=0)).tolist(),
                   bound_hits=int(hits.any(axis=1).sum()), local=None)
    if len(indices(names)) < len(NAMES) and scale is None:
        return summary
    spreads = [local_sd(sensitivity(z, 1e-5)[indices(names)], sigma, scale) for z in estimates]
    if any(sd is None for sd in spreads):
        raise ArithmeticError("unexpected singular fit")
    half = Z95*np.array(spreads)
    summary["local"] = dict(half_widths=half.tolist(), mean_width=(2*half.mean(axis=0)).tolist(),
                            coverage_counts=(abs(errors) <= half).sum(axis=0).tolist())
    return summary


def compare(z, noise, sigma, baseline):
    data = np.log(independent(z))+sigma*noise
    low, high = direct_intervals(data, sigma)
    target = (1+z[[1, 3, 5]])*np.array([.007, 2.9, .028])
    covers = (low <= target) & (target <= high)
    direct = dict(parameters=["Cls", "Rv_plus_Rpa", "Cd"], truth=target.tolist(),
                  lower=low.tolist(), upper=high.tolist(), joint_count=int(covers.all(axis=1).sum()),
                  coverage_counts=covers.sum(axis=0).tolist())
    rows = []
    for names in ([], ["LVEDP"]):
        old, = [t for t in baseline if t["extra"] == names and t["sigma"] == sigma]
        reference = summarize(np.array(old["estimates"]), z, names, sigma, None)
        np.testing.assert_allclose(reference["rms"], old["rms"], atol=1e-12, rtol=0)
        rows.append(reference)
        for scale in SCALES:
            estimates, gaps = zip(*(refit(y, names, penalty=(sigma/scale)**2) for y in data))
            row = summarize(np.array(estimates), z, names, sigma, scale)
            row.update(start_gaps=gaps, paired_wins=int(np.sum(
                np.linalg.norm(estimates-z, axis=1) <
                np.linalg.norm(old["estimates"]-z, axis=1))))
            rows.append(row)
    return dict(sigma=sigma, direct=direct, fits=rows)


def run(h_path, i_path):
    raw_h, raw_i = h_path.read_bytes(), i_path.read_bytes()
    points, design = load_points(json.loads(raw_h)), json.loads(raw_i)
    if (design["receipt_sha256"] != hashlib.sha256(raw_h).hexdigest()
            or design["scope"] != "synthetic_design_only" or design["parameters"] != list(NAMES)
            or design["base"] != BASE or design["candidates"] != EXTRA or design["seed"] != SEED):
        raise ValueError("unmatched 06H and 06I inputs")
    np.testing.assert_array_equal(points, design["points"])
    noise = np.array(design["noise"])
    np.testing.assert_array_equal(noise, np.random.default_rng(SEED).standard_normal((20, 13)))
    return dict(schema_version=1, scope="synthetic_only", paper_requalified=False,
                design_sha256=hashlib.sha256(raw_i).hexdigest(), parameters=NAMES,
                truth=points[0].tolist(), results=[
                    compare(points[0], noise, s, design["trials"]) for s in SIGMAS])


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2, allow_nan=False))
