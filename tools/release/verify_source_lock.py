"""Check actual native checkout identity for a frozen GUI candidate, not numerical acceptance."""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile

PATHS = {"coupling": "coupling", "coupled_cardio0d": "upstream-cardio0d",
         "coupled_cardio1d": "upstream-cardio1d"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate key: " + key)
        result[key] = value
    return result


def read_lock(path):
    lock = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    require(isinstance(lock, dict) and set(lock) == {"schema_version", "source_revisions"}
            and type(lock["schema_version"]) is int and lock["schema_version"] == 1,
            "invalid source lock schema")
    pins = lock["source_revisions"]
    require(isinstance(pins, dict) and set(pins) == set(PATHS)
            and all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{40}", v)
                    for v in pins.values()), "source lock requires three full commit SHAs")
    return pins


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args],
                                   text=True, stderr=subprocess.STDOUT).strip()


def head(path):
    require(path.is_dir(), "missing checkout: " + str(path))
    require(Path(git(path, "rev-parse", "--show-toplevel")).resolve() == path.resolve(),
            "not an independent checkout: " + str(path))
    sha = git(path, "rev-parse", "--verify", "HEAD")
    require(re.fullmatch(r"[0-9a-f]{40}", sha), "invalid checkout SHA")
    require(not git(path, "status", "--porcelain", "--untracked-files=no"),
            "tracked checkout is dirty: " + str(path))
    return sha


def verify(root, lock, compiler_only=False):
    pins = read_lock(lock)
    actual = {"gui_cardio0d": head(root)}
    for key, name in PATHS.items():
        if compiler_only and key != "coupling":
            continue
        actual[key] = head(root / name)
        require(actual[key] == pins[key], "source revision mismatch: " + key)
    return {"schema_version": 1, "scope": "compiler-only" if compiler_only else "native-candidate",
            "source_revisions": actual, "release_qualified": False}


def check_windows_notice(package, receipt):
    require(receipt["scope"] == "native-candidate", "full checkout required")
    with zipfile.ZipFile(package) as archive:
        matches = [i for i in archive.infolist()
                   if PurePosixPath(i.filename).parts[-2:] == ("multiscale", "NOTICE.txt")]
        require(len(matches) == 1 and 0 < matches[0].file_size <= 65536,
                "missing, duplicate or oversized Windows native notice")
        raw = archive.read(matches[0]).decode("utf-8")
    notice, _ = json.JSONDecoder(object_pairs_hook=unique_keys).raw_decode(raw)
    actual = receipt["source_revisions"]
    require(notice.get("source_revisions") == {
        "EONCardioCoupling": actual["coupling"],
        "EONCardio0D": actual["coupled_cardio0d"],
        "EONCardio1D": actual["coupled_cardio1d"]}, "Windows package native pins differ")
    receipt["windows_native_notice_checked"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--compiler-only", action="store_true")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--windows-package", type=Path)
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        receipt = verify(root, root / "tools/release/native-source-lock.json", args.compiler_only)
        if args.windows_package:
            check_windows_notice(args.windows_package, receipt)
        payload = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
        if args.receipt:
            with args.receipt.open("x", encoding="utf-8") as output:
                output.write(payload)
        print(payload, end="")
    except (ValueError, OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print("source lock rejected: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
