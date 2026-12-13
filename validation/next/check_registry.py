"""Check the evidence inventory without rerunning historical simulations.

Hash mismatch means the historical result needs impact review, not that
the physics has failed. An archived success is never promoted by this tool.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "validation/next/registry.json"


def git_hash(path):
    candidate = (ROOT / path).resolve()
    if not candidate.is_relative_to(ROOT) or not candidate.is_file():
        return None
    return subprocess.run(
        ["git", "hash-object", "--path=" + path, path],
        cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def check(registry, hash_file=git_hash):
    if registry["schema_version"] != 1:
        raise ValueError("Unsupported registry schema")
    records = registry["studies"]
    if len(records) != registry["historical_count"] or len({r["doi"] for r in records}) != len(records):
        raise ValueError("Historical study count or DOI duplication")
    statuses = set(registry["statuses"])
    changed = {}
    cache = {}

    def verify(group, owner):
        for path, expected in group.items():
            if len(expected) != 40 or any(c not in "0123456789abcdef" for c in expected):
                raise ValueError("Invalid Git blob SHA: " + path)
            if path not in cache:
                cache[path] = hash_file(path)
            if cache[path] != expected:
                changed.setdefault(owner, []).append(path)

    verify(registry["baseline_source_hashes"], "shared protocol")
    for r in records + registry["additional_studies"]:
        if r["status"] not in statuses:
            raise ValueError("Unknown status: " + r["study"])
        for key in ("source_url", "scope", "topology", "production", "reference",
                    "passed", "failed", "blocker", "parameter_provenance",
                    "conditions", "thresholds", "revalidation_triggers"):
            if not r[key]:
                raise ValueError(r["study"] + ": missing " + key)
        for group in ("input_git_blob_sha1", "source_git_blob_sha1",
                      "reference_evidence_git_blob_sha1"):
            verify(r[group], r["study"])
    return {"historical_studies": len(records),
            "historical_statuses": dict(collections.Counter(r["status"] for r in records)),
            "checked_paths": len(cache),
            "changed": {k: sorted(set(v)) for k, v in changed.items()},
            "meaning": "archive provenance check only; no new physical validation"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    args = parser.parse_args()
    report = check(json.loads(args.registry.read_text(encoding="utf-8")))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 2 if report["changed"] else 0


if __name__ == "__main__":
    sys.exit(main())
