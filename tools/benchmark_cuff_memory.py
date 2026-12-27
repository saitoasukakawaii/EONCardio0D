"""Compare cuff peak resident memory and exact outputs on macOS or Linux."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

CASE = Path(__file__).resolve().parents[1]/"examples/cuff/cuff_wrist.yaml"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(exe, cycles):
    with TemporaryDirectory() as tmp:
        cmd = [exe, CASE, "--cycles", str(cycles), "--out", tmp]
        with subprocess.Popen(cmd, stdout=subprocess.DEVNULL) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, cmd)
        hashes = {ext:digest(Path(tmp)/(CASE.stem+ext)) for ext in (".csv",".json")}
        return usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024), hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    if sys.platform not in ("linux", "darwin"):
        parser.error("Requires Linux or macOS wait4 peak memory units")
    rows = []
    for cycles in (8,32):
        reference = None
        for label, exe in (("baseline",args.baseline), ("candidate",args.candidate)):
            rss = []
            for _ in range(3):
                size, hashes = run(exe.resolve(strict=True),cycles)
                if reference is not None and hashes != reference:
                    raise RuntimeError(f"Different wrist outputs for {label} at {cycles} cycles")
                reference = hashes
                rss.append(size)
            rows.append(dict(cycles=cycles,version=label,rss_bytes=rss,median_bytes=median(rss),
                             sha256=reference))
    print(json.dumps(rows,indent=2))


if __name__ == "__main__":
    main()
