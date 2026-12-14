"""Recheck two immutable CI metadata ZIPs; never certify a production release."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
import zipfile


WINDOWS = {"mixed-payload/SHA256SUMS", "mixed-payload/NOTICE.txt",
           "mixed-payload/dependency-packages.txt", "mixed-package-sha256.txt",
           "mixed-windows-smoke.json", "source-lock-receipt.json"}
LINUX = {"linux-candidate-smoke.json", "source-lock-receipt.json", "build-environment.txt"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(raw):
    return {"bytes": len(raw), "sha256": digest(raw)}


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def json_value(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def hash_value(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def check_identity(value):
    require(isinstance(value, dict) and type(value.get("bytes")) is int
            and value["bytes"] > 0 and hash_value(value.get("sha256")), "invalid byte identity")


def read_archive(path, expected, members):
    require(path.stat().st_size <= 1024 * 1024, "metadata ZIP exceeds limit")
    raw = path.read_bytes()
    require(identity(raw) == expected, "artifact ZIP identity mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        items = z.infolist()
        require(len(items) == len(members) and {i.filename for i in items} == members,
                "unexpected or duplicate artifact member")
        require(sum(i.file_size for i in items) <= 1024 * 1024, "expanded ZIP exceeds limit")
        return {i.filename: z.read(i) for i in items}


def check_source(files, revisions, windows):
    receipt = json_value(files["source-lock-receipt.json"])
    require(receipt["schema_version"] == 1 and receipt["scope"] == "native-candidate"
            and receipt["release_qualified"] is False and receipt["source_revisions"] == revisions,
            "source receipt mismatch")
    if windows:
        require(receipt["windows_native_notice_checked"] is True, "Windows notice not checked")


def check_native(native):
    require(type(native["accepted_steps"]) is int and native["accepted_steps"] > 0,
            "no accepted steps")
    residual = native["max_interface_residual_m3"]
    require(type(residual) in (int, float) and math.isfinite(residual) and 0 <= residual < 1e-11,
            "invalid interface residual")
    prov = native["provenance"]
    for key in ("source_graph_sha256", "manifest_sha256", "completion_sha256"):
        require(hash_value(prov[key]), "invalid native provenance")
    for key in ("compiler_sha256", "runner_sha256", "python_sha256"):
        require(hash_value(prov["runtime"][key]), "invalid runtime provenance")
    return {"accepted_steps": native["accepted_steps"], "max_interface_residual_m3": residual}


def windows_review(files, revisions):
    check_source(files, revisions, True)
    smoke = json_value(files["mixed-windows-smoke.json"])
    require(smoke["format"] == "eon-windows-mixed-smoke-receipt" and smoke["schema_version"] == 2,
            "wrong Windows receipt format")
    package = smoke["package"]
    check_identity(package)
    require(package["method"] == "extracted_from_hashed_private_snapshot", "unbound Windows package")
    text = files["mixed-package-sha256.txt"].decode("utf-8-sig")
    require(re.findall(r"^Hash\s*:\s*([0-9A-Fa-f]{64})\s*$", text, re.M) == [package["sha256"].upper()],
            "Windows package digest mismatch")
    notice = json.JSONDecoder(object_pairs_hook=unique).raw_decode(
        files["mixed-payload/NOTICE.txt"].decode("utf-8-sig"))[0]
    require(notice["source_revisions"] == {"EONCardioCoupling": revisions["coupling"],
            "EONCardio0D": revisions["coupled_cardio0d"], "EONCardio1D": revisions["coupled_cardio1d"]},
            "Windows native notice mismatch")
    sums = {}
    for line in files["mixed-payload/SHA256SUMS"].decode("ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9_.+-]+)", line)
        require(match is not None and match[2] not in sums, "invalid Windows payload manifest")
        sums[match[2]] = match[1]
    for name in ("NOTICE.txt", "dependency-packages.txt"):
        require(sums[name] == digest(files["mixed-payload/" + name]), "Windows metadata digest mismatch")
    native = check_native(smoke)
    prov = smoke["provenance"]
    require(sums["eon-multiscale.exe"] == prov["runtime"]["runner_sha256"]
            and sums["multiscale_graph.py"] == prov["runtime"]["compiler_sha256"],
            "Windows runtime digest mismatch")
    inventory = smoke["native_file_inventory"]
    for name, key in (("graph.json", "source_graph_sha256"), ("manifest.json", "manifest_sha256"),
                      ("complete.json", "completion_sha256")):
        check_identity(inventory[name])
        require(inventory[name]["sha256"] == prov[key], "Windows inventory mismatch")
    return {"package": package, "native": native}


def linux_review(files, revisions):
    check_source(files, revisions, False)
    smoke = json_value(files["linux-candidate-smoke.json"])
    require(smoke["format"] == "eon-linux-gui-candidate-smoke" and smoke["schema_version"] == 1
            and smoke["platform"] == "linux-x86_64-ubuntu-24.04" and smoke["source_revisions"] == revisions,
            "Linux smoke identity mismatch")
    for key in ("package", "candidate_manifest", "dependency_receipt"):
        check_identity(smoke[key])
    require(identity(files["build-environment.txt"]) == smoke["dependency_receipt"],
            "Linux dependency receipt mismatch")
    require(smoke["native"]["offline_reopen"] == "original_identity_and_independent_audit_matched_no_live_job_request"
            and smoke["redistribution"] == "not_reviewed_no_binary_publication", "Linux scope mismatch")
    return {"package": smoke["package"], "native": check_native(smoke["native"])}


def review(registry, windows, linux):
    revisions = registry["source_revisions"]
    require(set(revisions) == {"gui_cardio0d", "coupling", "coupled_cardio0d", "coupled_cardio1d"}
            and all(re.fullmatch(r"[0-9a-f]{40}", v) for v in revisions.values()), "invalid candidate revisions")
    out = {}
    for platform, path, members, check in (("windows", windows, WINDOWS, windows_review),
                                          ("linux", linux, LINUX, linux_review)):
        record = registry[platform]
        out[platform] = check(read_archive(path, record["archive"], members), revisions)
        out[platform]["artifact_id"] = record["artifact_id"]
        out[platform]["archive"] = record["archive"]
    return {"schema_version": 1, "status": "short_smoke_metadata_pass", "release_qualified": False,
            "source_revisions": revisions, "platforms": out,
            "limitations": ["original candidate binary ZIPs and raw numerical fields not retained here",
                            "no full failure/recovery, clean-host installation or redistribution approval",
                            "no independent physiological or final release acceptance"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("registry", "windows", "linux", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = review(json_value(args.registry.read_bytes()), args.windows, args.linux)
    with args.report.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
