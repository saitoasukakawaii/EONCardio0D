"""Offline local profile-grid and fitted-coordinate covariance review.

No optimizer or forward solver is executed. Matching receipt fields and
hashing supplied files are consistency checks, not authenticated provenance.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
import sys

import numpy as np
from analyze_sensitivity import analyze, decode, number, require

NOISE = "independent_gaussian_variance_sigma_squared_over_positive_weight"
SCOPE = "local_stationary_grid_not_global_or_confidence_interval"
BACKENDS = ("native_adjoint", "eonopt_trust", "eonopt_matrix_free_trust")


def finite_vector(value, size, message):
    require(isinstance(value, list) and len(value) == size and
            all(number(x) for x in value), message)
    return value


def close(a, b, message, rtol=2e-9, atol=2e-10):
    require(number(a) and number(b) and math.isclose(a, b, rel_tol=rtol, abs_tol=atol),
            message)


def same_model(expected, actual, path="fitted_model"):
    """Check full original topology and transformed numeric fields."""
    if isinstance(expected, dict):
        require(isinstance(actual, dict) and set(expected) == set(actual), path + " fields differ")
        for k, v in expected.items():
            same_model(v, actual[k], path + "." + k)
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(expected) == len(actual), path + " length differs")
        for i, (a, b) in enumerate(zip(expected, actual)):
            same_model(a, b, path + "." + str(i))
    elif number(expected):
        close(expected, actual, path + " numeric mismatch", rtol=2e-12, atol=2e-12)
    else:
        require(type(expected) is type(actual) and expected == actual, path + " mismatch")


def model_at(job, z):
    model = {k: copy.deepcopy(job[k]) for k in
             ("nodes", "branches", "phases", "inventory_ml", "scheme")}
    # Native serialization follows node/branch declaration order rather than
    # the arbitrary ordering of phase storage and open-branch input lists.
    nodes = model["nodes"]
    branches = [b["name"] for b in model["branches"]]
    require(len(set(nodes)) == len(nodes) and len(set(branches)) == len(branches),
            "duplicate model identity")
    for phase in model["phases"]:
        storage = {s["node"]: s for s in phase["storage"]}
        require(len(storage) == len(phase["storage"]) == len(nodes) and
                set(storage) == set(nodes), "invalid phase storage layout")
        phase["storage"] = [storage[node] for node in nodes]
        opened = phase["open_branches"]
        require(len(set(opened)) == len(opened) and set(opened) <= set(branches),
                "invalid open branch layout")
        phase["open_branches"] = [b for b in branches if b in opened]
    for v, coordinate in zip(job["variables"], z):
        q = coordinate * v["scale"]
        require(number(q), "nonfinite coordinate transform")
        if v["kind"] == "resistance":
            matches = [b for b in model["branches"] if b["name"] == v["name"]]
            require(len(matches) == 1 and v["phase"] == "*", "invalid resistance identity")
            matches[0]["resistance"] *= math.exp(q)
        else:
            matched = 0
            for phase in model["phases"]:
                if v["phase"] not in ("*", phase["name"]):
                    continue
                entries = [s for s in phase["storage"] if s["node"] == v["name"]]
                require(len(entries) == 1, "invalid storage identity")
                if v["kind"] == "compliance":
                    entries[0]["compliance"] *= math.exp(q)
                else:
                    entries[0]["reference_volume"] += q
                matched += 1
            require(matched > 0, "unknown coordinate phase")
    return model


def job_layout(job):
    require(isinstance(job, dict) and type(job.get("schema_version")) is int and
            job["schema_version"] == 1 and job.get("scheme") in ("backward_euler", "trapezoidal"),
            "unsupported job")
    backend = job.get("backend", "native_adjoint")
    require(backend in BACKENDS, "unsupported profile backend")
    variables, rows = job.get("variables"), job.get("observations")
    require(isinstance(variables, list) and 2 <= len(variables) <= 16 and
            isinstance(rows, list) and 1 <= len(rows) <= 64, "invalid profile dimensions")
    for i, v in enumerate(variables):
        require(isinstance(v, dict) and v.get("kind") in
                ("resistance", "compliance", "reference_volume") and
                all(isinstance(v.get(k), str) and v[k] for k in ("name", "phase")) and
                all(number(v.get(k)) for k in ("scale", "lower", "upper", "initial", "prior", "penalty")) and
                v["scale"] > 0 and v["lower"] < v["upper"] and
                v["lower"] <= v["initial"] <= v["upper"] and v["penalty"] == 0,
                "invalid unregularized coordinate")
        for w in variables[:i]:
            require(not (v["kind"] == w["kind"] and v["name"] == w["name"] and
                         (v["phase"] == w["phase"] or "*" in (v["phase"], w["phase"]))),
                    "overlapping coordinates")
    ids = set()
    training = []
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] and
                row["id"] not in ids and row.get("role") in ("training", "holdout") and
                row.get("kind") in ("pressure", "volume", "flow", "transport") and
                all(isinstance(row.get(k), str) and row[k] for k in ("phase", "name")) and
                type(row.get("step")) is int and row["step"] >= 0 and
                number(row.get("weight")) and row["weight"] >= 0 and number(row.get("target")),
                "invalid observation identity")
        ids.add(row["id"])
        if row["role"] == "training":
            training.append(row)
    require(1 <= len(training) <= 16 and any(row["weight"] > 0 for row in training),
            "invalid training weight or size")
    return variables, rows, training, backend


def verify_fit(job, fit, full, free, backend, require_stationary):
    variables = job["variables"]
    n = len(variables)
    finite_vector(full, n, "invalid full coordinate vector")
    require(all(v["lower"] <= z <= v["upper"] for v, z in zip(variables, full)),
            "coordinate outside original bounds")
    require(isinstance(fit, dict) and fit.get("schema_version") == 1 and
            fit.get("backend") == backend and type(fit.get("converged")) is bool and
            type(fit.get("stationary")) is bool, "invalid fit receipt")
    require(finite_vector(fit.get("coordinates"), len(free), "invalid nuisance vector") ==
            [full[i] for i in free], "full and nuisance coordinates disagree")
    g = finite_vector(fit.get("gradient"), len(free), "invalid gradient")
    require(number(fit.get("regularization_loss")) and fit["regularization_loss"] == 0,
            "regularized fit is not a data likelihood")
    pg = max(abs(full[i] - min(variables[i]["upper"],
                               max(variables[i]["lower"], full[i] - value)))
             for i, value in zip(free, g))
    close(fit.get("projected_gradient_inf"), pg, "projected stationarity mismatch")
    tol = fit.get("gradient_tolerance")
    require(number(tol) and tol > 0, "invalid stationarity tolerance")
    if "gradient_tolerance" in job.get("options", {}):
        require(tol == job["options"]["gradient_tolerance"], "job stationarity tolerance mismatch")
    if require_stationary:
        require(fit["converged"] and fit["stationary"] and fit.get("status") == "converged" and
                fit["projected_gradient_inf"] <= tol and pg <= tol + 2e-10,
                "fit is not accepted stationary")
    rows = fit.get("observations")
    require(isinstance(rows, list) and len(rows) == len(job["observations"]), "observation layout mismatch")
    contributions = []
    for original, row in zip(job["observations"], rows):
        require(isinstance(row, dict) and all(row.get(k) == original[k] for k in
                ("id", "role", "weight", "target")), "observation identity mismatch")
        require(number(row.get("predicted")) and number(row.get("residual")) and
                number(row.get("weight")) and number(row.get("target")), "nonfinite observation receipt")
        residual = row["predicted"] - original["target"]
        close(row["residual"], residual, "residual mismatch")
        if original["role"] == "training":
            term = math.sqrt(original["weight"]) * residual
            contributions.append(0.5 * term * term)
    loss = math.fsum(contributions)
    require(number(fit.get("data_loss")) and fit["data_loss"] >= 0, "invalid data loss")
    close(fit["data_loss"], loss, "training loss mismatch", rtol=2e-9, atol=2e-10)
    same_model(model_at(job, full), fit.get("fitted_model"))
    return fit["data_loss"]


def endpoint(grid, ratios, index, side, bound, cutoff):
    neighbor = index + side
    x, y = grid[index], ratios[index]
    if not 0 <= neighbor < len(grid):
        return {"status": "parameter_bound" if x == bound else "grid_edge",
                "accepted_sample": x, "crossing_bracket": None, "linear_crossing_estimate": None}
    a, b = grid[neighbor], ratios[neighbor]
    require(y <= cutoff < b, "invalid crossing bracket")
    # Convex interpolation in LR space, never a certified root.
    t = (cutoff - y) / (b - y)
    estimate = (1.0 - t) * x + t * a
    require(number(estimate), "nonfinite crossing estimate")
    return {"status": "bracketed", "accepted_sample": x,
            "crossing_bracket": sorted([x, a]), "linear_crossing_estimate": estimate}


def threshold_runs(grid, ratios, lower, upper, cutoff):
    """Keep distinct sampled runs; do not invent unsampled connectivity."""
    require(len(grid) == len(ratios) and len(grid) >= 2 and
            all(number(x) for x in grid) and all(a < b for a, b in zip(grid, grid[1:])) and
            all(number(y) and y >= 0 for y in ratios) and
            number(lower) and number(upper) and lower <= grid[0] < grid[-1] <= upper and
            number(cutoff) and cutoff > 0, "invalid likelihood grid")
    runs = []
    start = None
    for i in range(len(grid) + 1):
        inside = i < len(grid) and ratios[i] <= cutoff
        if inside and start is None:
            start = i
        if not inside and start is not None:
            stop = i - 1
            runs.append({"sample_indices": list(range(start, i)),
                         "sample_range": [grid[start], grid[stop]],
                         "left": endpoint(grid, ratios, start, -1, lower, cutoff),
                         "right": endpoint(grid, ratios, stop, 1, upper, cutoff)})
            start = None
    return runs


def covariance_review(job, baseline, sensitivity, sigma, level):
    require(isinstance(sensitivity, dict) and sensitivity.get("scheme") == job["scheme"],
            "sensitivity scheme mismatch")
    z = baseline["coordinates"]
    variables = sensitivity.get("variables")
    require(isinstance(variables, list) and len(variables) == len(z), "sensitivity coordinate layout mismatch")
    for original, v, coordinate in zip(job["variables"], variables, z):
        require(isinstance(v, dict) and all(v.get(k) == original[k] for k in
                ("kind", "name", "phase", "scale", "lower", "upper", "penalty")) and
                number(v.get("z")) and v["z"] == coordinate, "sensitivity not at exact fitted coordinates")
    source_rows = [r for r in job["observations"] if r["role"] == "training"]
    baseline_rows = [r for r in baseline["observations"] if r["role"] == "training"]
    rows = sensitivity.get("training_observations")
    require(isinstance(rows, list) and len(rows) == len(source_rows), "sensitivity training layout mismatch")
    for original, fit_row, row in zip(source_rows, baseline_rows, rows):
        require(isinstance(row, dict) and all(row.get(k) == original[k] for k in
                ("id", "phase", "step", "kind", "name", "weight", "target")),
                "sensitivity training identity mismatch")
        close(row.get("predicted"), fit_row["predicted"], "sensitivity prediction mismatch")
    analysis = analyze(sensitivity, sigma, level)
    covariance = analysis["covariance_z"]
    correlation = None
    if covariance is not None:
        c = np.asarray(covariance)
        sd = np.sqrt(np.diag(c))
        # Divide in two stages, avoiding overflow in outer products of SDs.
        with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
            corr = (c / sd[:, None]) / sd[None, :]
        require(np.isfinite(corr).all() and np.max(np.abs(corr)) <= 1 + 2e-10,
                "invalid correlation matrix")
        correlation = np.clip(corr, -1.0, 1.0).tolist()
    return {"scope": "local_linearized_at_reported_fit_not_profile_interval",
            "matching": "coordinates_training_metadata_and_predictions_not_authenticated_source",
            "rank": analysis["rank"], "nullity": analysis["nullity"],
            "singular_values": analysis["singular_values"],
            "covariance_z": covariance, "correlation_z": correlation,
            "wald_intervals_z": analysis["intervals_z"],
            "covariance_unavailable_reason": analysis["covariance_unavailable_reason"]}


def review(job, report, level=0.95, sensitivity=None):
    variables, _, _, backend = job_layout(job)
    n = len(variables)
    require(number(level) and 0 < level < 1 and 0.5 < (1 + level) / 2 < 1, "invalid nominal level")
    cutoff = NormalDist().inv_cdf((1 + level) / 2)**2
    require(isinstance(report, dict) and type(report.get("schema_version")) is int and
            report["schema_version"] == 1 and report.get("format") == "eon-phase-profile-likelihood" and
            report.get("scope") == SCOPE and report.get("noise_model") == NOISE and
            type(report.get("complete")) is bool, "unsupported profile report")
    index = report.get("fixed_coordinate_index")
    require(type(index) is int and 0 <= index < n, "invalid fixed coordinate")
    free = [i for i in range(n) if i != index]
    require(report.get("nuisance_indices") == free, "nuisance layout mismatch")
    grid = report.get("requested_grid")
    lower, upper = variables[index]["lower"], variables[index]["upper"]
    require(isinstance(grid, list) and 2 <= len(grid) <= 9 and
            all(number(x) and lower <= x <= upper for x in grid) and
            all(a < b for a, b in zip(grid, grid[1:])), "invalid profile grid")
    sigma = report.get("sigma_scale")
    require(number(sigma) and sigma > 0 and number(sigma*sigma) and sigma*sigma > 0,
            "invalid noise scale")
    baseline = report.get("baseline_fit")
    require(isinstance(baseline, dict), "missing baseline receipt")
    complete = report["complete"]
    status = report.get("status")
    require(status in ("complete_local_grid", "baseline_nonconverged", "incomplete_local_grid",
                       "baseline_inconsistent") and complete == (status == "complete_local_grid"),
            "inconsistent completion status")
    base_z = finite_vector(baseline.get("coordinates"), n, "invalid baseline coordinates")
    base_loss = verify_fit(job, baseline, base_z, list(range(n)), backend,
                           status != "baseline_nonconverged")
    if status == "baseline_nonconverged":
        require(not (baseline["converged"] and baseline["stationary"]),
                "baseline completion status mismatch")
    points = report.get("points")
    require(isinstance(points, list) and len(points) ==
            (0 if status == "baseline_nonconverged" else len(grid)), "point count mismatch")
    out = {"schema_version": 1, "format": "eon-phase-profile-review",
           "scope": "sampled_local_likelihood_threshold_review_not_certified_confidence_interval",
           "confidence_interval_certified": False, "nominal_level": level,
           "cutoff_kind": "nominal_chi_square_1_regularity_not_established", "cutoff": cutoff,
           "profile_status": status, "fixed_coordinate_index": index,
           "fixed_variable": variables[index], "baseline_coordinates": base_z,
           "sigma_scale": sigma, "grid": grid, "ratios": None,
           "compatible_sample_runs": None, "local_covariance": None,
           "limitations": ["finite grid cannot exclude hidden crossings or disconnected unsampled regions",
                           "stationary local fits do not establish global minima or likelihood regularity",
                           "input consistency and byte hashes do not authenticate native execution"]}
    if not complete:
        out["status"] = "withheld_incomplete_profile"
        return out
    ratios = []
    for x, point in zip(grid, points):
        require(isinstance(point, dict) and point.get("status") == "stationary_local_point" and
                number(point.get("fixed_coordinate")) and point["fixed_coordinate"] == x,
                "invalid accepted point")
        full = finite_vector(point.get("full_coordinates"), n, "invalid full point coordinates")
        require(full[index] == x, "fixed coordinate not exact")
        loss = verify_fit(job, point.get("nuisance_fit"), full, free, backend, True)
        delta = loss - base_loss
        require(delta >= -1e-10 * max(1.0, abs(loss), abs(base_loss)), "point below baseline")
        close(point.get("delta_data_loss"), delta, "delta loss mismatch", rtol=2e-12, atol=2e-12)
        require(type(point.get("roundoff_clamped")) is bool and point["roundoff_clamped"] == (delta < 0),
                "roundoff status mismatch")
        ratio = 2.0 * (max(0.0, delta) / (sigma*sigma))
        close(point.get("minus_two_log_likelihood_ratio"), ratio, "likelihood ratio mismatch",
              rtol=2e-12, atol=2e-12)
        ratios.append(ratio)
    out["ratios"] = ratios
    out["compatible_sample_runs"] = threshold_runs(grid, ratios, lower, upper, cutoff)
    out["status"] = "sampled_threshold_review"
    out["baseline_within_grid"] = grid[0] <= base_z[index] <= grid[-1]
    out["baseline_on_or_near_bound"] = any(
        min(z-v["lower"], v["upper"]-z) <=
        1e-10 * max(1.0, abs(z), abs(v["lower"]), abs(v["upper"]))
        for v, z in zip(variables, base_z))
    if sensitivity is not None:
        out["local_covariance"] = covariance_review(job, baseline, sensitivity, sigma, level)
    return out


def read_json(path, limit):
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    require(len(raw) <= limit, "input exceeds byte limit")
    return decode(raw), hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path, help="original JSON-form job (not YAML)")
    parser.add_argument("profile", type=Path)
    parser.add_argument("--sensitivity", type=Path)
    parser.add_argument("--level", type=float, default=0.95)
    args = parser.parse_args()
    try:
        job, jsha = read_json(args.job, 1024*1024)
        profile, psha = read_json(args.profile, 4*1024*1024)
        sensitivity, ssha = (None, None) if args.sensitivity is None else read_json(args.sensitivity, 4*1024*1024)
        result = review(job, profile, args.level, sensitivity)
        result["input_sha256"] = {"job": jsha, "profile": psha, "sensitivity": ssha}
        print(json.dumps(result, indent=2, allow_nan=False))
        return 2 if result["status"] == "withheld_incomplete_profile" else 0
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError,
            AttributeError, RecursionError, np.linalg.LinAlgError) as exc:
        print("profile review: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
