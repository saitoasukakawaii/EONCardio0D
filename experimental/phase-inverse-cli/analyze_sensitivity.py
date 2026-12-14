"""Independent dense SVD and conditional local Gaussian design analysis.

No optimizer execution, no inference of measurement noise from residuals,
no pseudoinverse covariance on unidentifiable coordinates.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
import sys

import numpy as np

LIMIT = 4 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate JSON key: " + key)
        obj[key] = value
    return obj


def decode(raw):
    require(len(raw) <= LIMIT, "report exceeds byte limit")
    def reject(value):
        raise ValueError("nonfinite JSON token: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def analyze(report, sigma_scale=None, level=.95):
    require(isinstance(report, dict) and report.get("format") == "eon-phase-data-sensitivity"
            and type(report.get("schema_version")) is int and report["schema_version"] == 1
            and report.get("evaluation_point") == "job_initial_coordinates"
            and report.get("optimizer_executed") is False
            and report.get("jacobian_convention") == "sqrt(weight)*d_prediction/d_z",
            "unsupported sensitivity report")
    require(number(level) and 0 < level < 1, "invalid interval level")
    if sigma_scale is not None:
        require(number(sigma_scale) and sigma_scale > 0, "sigma scale must be positive")
    variables, observations, matrix = (report.get(k) for k in
        ("variables", "training_observations", "weighted_jacobian"))
    require(isinstance(variables, list) and 1 <= len(variables) <= 64
            and isinstance(observations, list) and 1 <= len(observations) <= 64,
            "invalid dimensions")
    m, n = len(observations), len(variables)
    seen = []
    for v in variables:
        require(isinstance(v, dict) and v.get("kind") in ("resistance", "compliance", "reference_volume")
                and all(isinstance(v.get(k), str) and v[k] for k in ("name", "phase"))
                and all(number(v.get(k)) for k in ("z", "lower", "upper", "scale", "penalty"))
                and v["lower"] < v["upper"] and v["lower"] <= v["z"] <= v["upper"]
                and v["scale"] > 0 and v["penalty"] >= 0, "invalid coordinate metadata")
        require(v["kind"] != "resistance" or v["phase"] == "*", "invalid resistance phase")
        require(not any(w["kind"] == v["kind"] and w["name"] == v["name"] and
                        (w["phase"] == v["phase"] or "*" in (w["phase"], v["phase"]))
                        for w in seen), "overlapping coordinates")
        seen.append(v)
    ids = set()
    for o in observations:
        require(isinstance(o, dict) and all(isinstance(o.get(k), str) and o[k]
                for k in ("id", "phase", "name")) and o.get("kind") in
                ("pressure", "volume", "flow", "transport") and type(o.get("step")) is int
                and o["step"] >= 0 and all(number(o.get(k)) for k in ("weight", "target", "predicted"))
                and o["weight"] >= 0 and o["id"] not in ids, "invalid training observation")
        ids.add(o["id"])
    require(any(o["weight"] > 0 for o in observations), "no positive training weights")
    require(isinstance(matrix, list) and len(matrix) == m and
            all(isinstance(row, list) and len(row) == n and all(number(x) for x in row)
                for row in matrix), "invalid weighted Jacobian")
    require(all(o["weight"] != 0 or all(x == 0 for x in row)
                for o, row in zip(observations, matrix)), "nonzero derivative in a zero-weight row")
    j = np.asarray(matrix, dtype=np.float64)
    _, s, vt = np.linalg.svd(j, full_matrices=False)
    rel, absolute = report.get("relative_cutoff"), report.get("absolute_cutoff")
    require(number(rel) and 0 < rel < 1 and number(absolute) and absolute >= 0,
            "invalid rank cutoffs")
    cutoff = max(absolute, rel * float(s[0]))
    rank = int(np.count_nonzero(s > cutoff))
    native = report.get("data_rank")
    require(isinstance(native, dict) and type(native.get("rank")) is int and native["rank"] == rank
            and native.get("nullity") == n - rank, "native/independent rank mismatch")
    native_s = native.get("singular_values")
    require(isinstance(native_s, list) and len(native_s) == min(m, n)
            and all(number(x) and x >= 0 for x in native_s)
            and np.allclose(s, native_s, rtol=2e-7, atol=5e-12 * s[0]),
            "native/independent singular value mismatch")
    require(number(native.get("cutoff")) and math.isclose(native["cutoff"], cutoff,
            rel_tol=2e-7, abs_tol=5e-12 * float(s[0])), "native/independent cutoff mismatch")
    with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
        gn = j.T @ j
    require(np.isfinite(gn).all(), "information matrix overflow")
    out = {"schema_version": 1, "scope": "local_linearized_design_not_fitted_uncertainty",
           "evaluation_point": report["evaluation_point"], "variables": variables,
           "training_ids": [o["id"] for o in observations], "rank": rank,
           "nullity": n-rank, "singular_values": s.tolist(), "cutoff": cutoff,
           "weighted_gauss_newton": gn.tolist(), "fisher_information": None,
           "covariance_z": None, "intervals_z": None, "covariance_unavailable_reason": None,
           "sigma_scale": sigma_scale, "interval_level": level}
    reasons = []
    if sigma_scale is None:
        reasons.append("no explicit independent Gaussian inverse-variance noise model")
    else:
        variance = sigma_scale * sigma_scale
        require(math.isfinite(variance) and variance > 0, "noise scale squared is not representable")
        with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
            fisher = gn / variance
        require(np.isfinite(fisher).all(), "Fisher information overflow")
        out["fisher_information"] = fisher.tolist()
    if rank != n:
        reasons.append("rank deficient; no full-coordinate covariance")
    if any(v["penalty"] > 0 for v in variables):
        reasons.append("regularized estimator covariance is not data-only covariance")
    if any(min(v["z"]-v["lower"], v["upper"]-v["z"]) <= 1e-10 *
           max(1., abs(v["z"]), abs(v["lower"]), abs(v["upper"])) for v in variables):
        reasons.append("coordinate at or numerically near bound")
    if reasons:
        out["covariance_unavailable_reason"] = "; ".join(reasons)
        return out
    with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
        factors = sigma_scale / s
        scaled_v = vt.T * factors
        covariance = scaled_v @ scaled_v.T
    require(np.isfinite(covariance).all() and np.all(np.diag(covariance) > 0),
            "covariance is not representable")
    out["covariance_z"] = covariance.tolist()
    quantile = NormalDist().inv_cdf((1 + level) / 2)
    intervals = []
    for v, std in zip(variables, np.sqrt(np.diag(covariance))):
        lo, hi = v["z"] - quantile*float(std), v["z"] + quantile*float(std)
        require(math.isfinite(lo) and math.isfinite(hi), "normal interval overflow")
        intervals.append({"sd": float(std), "lower": lo, "upper": hi,
                          "crosses_bounds": lo < v["lower"] or hi > v["upper"]})
    out["intervals_z"] = intervals
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--known-sigma-scale", type=float, help="declare independent errors with Var(y_i)=scale^2/weight_i for positive weights")
    parser.add_argument("--level", type=float, default=.95)
    args = parser.parse_args()
    try:
        with args.report.open("rb") as f:
            raw = f.read(LIMIT+1)
        result = analyze(decode(raw), args.known_sigma_scale, args.level)
        result["source_sha256"] = hashlib.sha256(raw).hexdigest()
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, OverflowError, TypeError, np.linalg.LinAlgError) as exc:
        print("sensitivity analysis: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
