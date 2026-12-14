"""Check the four DOYLE qualification receipts added in PR 133, offline.

Requires Git history for the accepted merges. The temporary PR test-merge
objects may be absent from a normal clone; this is reported explicitly.
This checks selected Git blobs, not numerical results or artifact contents.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

RECEIPTS = (
    "doyle2021-matrix-free-trust-receipt.json",
    "doyle2021-operator-benchmark-receipt.json",
    "doyle2021-four-backend-cli-receipt.json",
    "doyle2021-phase-inverse-editor-receipt.json",
)
PREFIX = "docs/literature-refresh/"
RUN_PREFIX = "https://github.com/saitoasukakawaii/EONCardio0D/actions/runs/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


def positive(value):
    return type(value) is int and value > 0


def safe_path(path):
    return (isinstance(path, str) and bool(path) and "\\" not in path
            and ":" not in path and not any(ord(c) < 32 for c in path)
            and all(part not in ("", ".", "..") for part in path.split("/"))
            and not PurePosixPath(path).is_absolute())


def parse_receipt(raw):
    r = json.loads(raw, object_pairs_hook=unique_object)
    require(isinstance(r, dict) and type(r.get("schema_version")) is int
            and r["schema_version"] == 1, "unsupported receipt schema")
    require(all(sha(r.get(k)) for k in ("producing_head", "tested_merge_sha",
                                      "accepted_main_merge_sha")), "invalid commit SHA")
    require(positive(r.get("pr")) and positive(r.get("run_id"))
            and r.get("run_url") == RUN_PREFIX + str(r["run_id"]), "invalid PR/run identity")
    require(isinstance(r.get("scope"), str) and bool(r["scope"].strip())
            and isinstance(r.get("limitations"), list) and bool(r["limitations"])
            and all(isinstance(x, str) and x.strip() for x in r["limitations"]),
            "missing scope/limitations")
    blobs = r.get("selected_matching_git_blob_sha1")
    require(isinstance(blobs, dict) and bool(blobs)
            and all(safe_path(p) and sha(h) for p, h in blobs.items()), "invalid selected blob map")
    platforms = r.get("platform")
    require(isinstance(platforms, dict) and set(platforms) == {"ubuntu-24.04", "windows-2022"}
            and all(isinstance(v, dict) and positive(v.get("job_id"))
                    for v in platforms.values()), "invalid platform job identities")
    require(len({v["job_id"] for v in platforms.values()}) == 2, "duplicate platform job")
    return r


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=False)


def resolve(repo, ref):
    p = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    return p.stdout.decode("ascii").strip() if p.returncode == 0 else None


def blob_at(repo, revision, path):
    p = git(repo, "ls-tree", "-z", revision, "--", ":(literal)" + path)
    require(p.returncode == 0, f"git ls-tree failed: {revision}:{path}")
    if not p.stdout:
        return None
    meta, name = p.stdout.rstrip(b"\0").split(b"\t", 1)
    mode, kind, oid = meta.decode("ascii").split()
    require(name.decode("utf-8") == path and kind == "blob"
            and mode in ("100644", "100755"), f"not a regular file: {revision}:{path}")
    return oid


def audit_receipt(repo, ref, receipt, require_tested=False, require_current=False):
    accepted = receipt["accepted_main_merge_sha"]
    tested = receipt["tested_merge_sha"]
    blobs = receipt["selected_matching_git_blob_sha1"]
    require(resolve(repo, accepted) == accepted, "accepted merge unavailable; fetch full history")
    require(git(repo, "merge-base", "--is-ancestor", accepted, ref).returncode == 0,
            "accepted merge is not an ancestor of the audited revision (or history is shallow)")
    tested_available = resolve(repo, tested) == tested
    require(tested_available or not require_tested, "temporary tested merge unavailable")
    drift = []
    for path, expected in sorted(blobs.items()):
        require(blob_at(repo, accepted, path) == expected, f"accepted blob mismatch: {path}")
        if tested_available:
            require(blob_at(repo, tested, path) == expected, f"tested blob mismatch: {path}")
        if blob_at(repo, ref, path) != expected:
            drift.append(path)
    require(not require_current or not drift, "current selected blob drift: " + ", ".join(drift))
    return {"pr": receipt["pr"], "accepted_blob_count": len(blobs),
            "tested_merge": "matched" if tested_available else "unavailable",
            "current_drift": drift}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--ref", default="HEAD", help="Git commit/ref; not the working tree")
    parser.add_argument("--require-tested", action="store_true")
    parser.add_argument("--require-current", action="store_true")
    args = parser.parse_args(argv)
    try:
        ref = resolve(args.repo, args.ref)
        require(sha(ref), "cannot resolve audited revision")
        results = []
        for name in RECEIPTS:
            path = PREFIX + name
            raw = git(args.repo, "show", ref + ":" + path)
            require(raw.returncode == 0, f"receipt missing: {path}")
            try:
                results.append(audit_receipt(args.repo, ref, parse_receipt(raw.stdout),
                                             args.require_tested, args.require_current))
            except ValueError as error:
                raise ValueError(f"{name}: {error}") from error
        print(json.dumps({"revision": ref, "receipts": results,
                          "scope": "selected Git blobs only; no numerical or artifact verification"}, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(f"receipt audit failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
