"""Deterministic JSON observation perturbation recipe for synthetic validation.

No optimizer, random sampler, imputation, or automatic noise inference.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

LIMIT = 1024 * 1024
RECEIPT_LIMIT = 4 * LIMIT
BACKENDS = ("native_adjoint", "eonopt_pattern", "eonopt_trust", "eonopt_matrix_free_trust")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("nonfinite JSON token: " + value)


def parse_float(value):
    result = float(value)
    require(math.isfinite(result), "nonfinite JSON number")
    return result


def decode(raw):
    require(isinstance(raw, bytes) and 0 < len(raw) <= LIMIT, "invalid input byte length")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=reject_constant, parse_float=parse_float)


def encode(value, limit=LIMIT):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")) + "\n").encode("utf-8")
    require(len(raw) <= limit, "output exceeds byte limit")
    return raw


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identifier(value):
    return isinstance(value, str) and 0 < len(value.encode("utf-8")) <= 128 and "\x00" not in value


def layout(job):
    require(isinstance(job, dict) and type(job.get("schema_version")) is int and
            job["schema_version"] == 1, "expected a version-1 JSON inverse job")
    backend = job.get("backend", "native_adjoint")
    require(backend in BACKENDS, "unsupported inverse backend")
    rows = job.get("observations")
    limit = 4096 if backend == "eonopt_matrix_free_trust" else 256
    require(isinstance(rows, list) and 1 <= len(rows) <= limit, "invalid observation count")
    by_id = {}
    for row in rows:
        require(isinstance(row, dict) and identifier(row.get("id")) and
                row["id"] not in by_id and row.get("role") in ("training", "holdout") and
                finite(row.get("target")) and finite(row.get("weight")) and row["weight"] >= 0,
                "invalid observation identity, target or weight")
        by_id[row["id"]] = row
    require(any(r["role"] == "training" and r["weight"] > 0 for r in rows),
            "original job has no positive training weight")
    return by_id


def prepare(job_raw, recipe_raw):
    """Return exact canonical job and receipt bytes; never mutate source input."""
    job, recipe = decode(job_raw), decode(recipe_raw)
    by_id = layout(job)
    require(isinstance(recipe, dict) and set(recipe) ==
            {"schema_version", "sigma_scale", "missing_training_ids", "standardized_errors"} and
            type(recipe.get("schema_version")) is int and recipe["schema_version"] == 1,
            "unsupported recipe")
    sigma = recipe["sigma_scale"]
    require(finite(sigma) and sigma > 0 and finite(sigma*sigma) and sigma*sigma > 0,
            "positive representable noise variance required")
    missing = recipe["missing_training_ids"]
    errors = recipe["standardized_errors"]
    require(isinstance(missing, list) and len(missing) <= len(by_id) and
            all(identifier(x) for x in missing) and len(set(missing)) == len(missing),
            "invalid missing training IDs")
    require(isinstance(errors, dict) and len(errors) <= len(by_id) and
            all(identifier(k) and finite(v) for k, v in errors.items()),
            "invalid standardized errors")
    missing_set = set(missing)
    require(not (missing_set & errors.keys()), "missing row cannot also be perturbed")
    for identity in missing_set | errors.keys():
        require(identity in by_id and by_id[identity]["role"] == "training",
                "recipe may reference only existing training IDs")
    for identity in errors:
        require(by_id[identity]["weight"] > 0, "zero-weight row cannot be perturbed")

    prepared = copy.deepcopy(job)
    prepared["observations"] = []
    removed, changed = [], []
    for row in job["observations"]:
        identity = row["id"]
        if identity in missing_set:
            removed.append({"id": identity, "weight": row["weight"], "target": row["target"]})
            continue
        new = copy.deepcopy(row)
        if identity in errors:
            # Prescribed standardized error; not a random draw.
            shift = (sigma / math.sqrt(row["weight"])) * errors[identity]
            target = row["target"] + shift
            require(finite(shift) and finite(target), "perturbed target not representable")
            new["target"] = target
            changed.append({"id": identity, "weight": row["weight"], "standardized_error": errors[identity],
                            "original_target": row["target"], "perturbed_target": target,
                            "target_shift": shift})
        prepared["observations"].append(new)
    layout(prepared)
    new_raw = encode(prepared)
    rows = prepared["observations"]
    training = [r for r in rows if r["role"] == "training"]
    receipt = {
        "schema_version": 1, "format": "eon-phase-observation-scenario",
        "scope": "deterministic_prescribed_synthetic_perturbation_not_stochastic_sampling",
        "weight_assumption": "positive_training_weight_is_relative_inverse_variance",
        "sigma_scale": sigma, "noise_generated_randomly": False, "optimizer_executed": False,
        "source_job_sha256": sha(job_raw), "recipe_sha256": sha(recipe_raw),
        "prepared_job_sha256": sha(new_raw), "prepared_job_bytes": len(new_raw),
        "original_observation_count": len(job["observations"]),
        "prepared_observation_count": len(rows), "training_count": len(training),
        "positive_training_count": sum(r["weight"] > 0 for r in training),
        "holdout_count": sum(r["role"] == "holdout" for r in rows),
        "removed_training_rows": removed, "perturbed_training_rows": changed,
        "limitations": ["no native model validation, imputation or statistical noise estimation",
                        "holdouts, model, weights and optimizer settings are preserved",
                        "hashes establish byte identity, not authenticated provenance"]
    }
    return new_raw, encode(receipt, RECEIPT_LIMIT)


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "input exceeds byte limit")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--emit", choices=("job", "receipt"), required=True)
    parser.add_argument("--output", type=Path, help="create a new file, never overwrite")
    args = parser.parse_args()
    try:
        job, receipt = prepare(read(args.job), read(args.recipe))
        raw = job if args.emit == "job" else receipt
        if args.output is None:
            sys.stdout.buffer.write(raw)
        else:
            with args.output.open("xb") as stream:
                stream.write(raw)
        return 0
    except (OSError, ValueError, TypeError, OverflowError, UnicodeError, RecursionError) as exc:
        print("observation scenario: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
