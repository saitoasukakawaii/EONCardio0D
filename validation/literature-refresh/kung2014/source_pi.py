"""Build an isolated diagnostic with only the published angular constant changed.

Run in a checkout with a C++17 compiler and pkg-config for yaml-cpp/jsoncpp.
The result is a local comparison executable, never linked into EON.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT/"src"
BEFORE = "constexpr double turn = 6.2831853071795864769;"
AFTER = "constexpr double turn = 2*3.14159265;"


def build(out):
    original = (SRC/"config.cpp").read_text(encoding="utf8")
    if original.count(BEFORE)!=1 or AFTER in original:
        raise ValueError("Review the current analytic pressure law before changing its angular constant")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    isolated = out/"source_pi.cpp"
    isolated.write_text(original.replace(BEFORE,AFTER),encoding="utf8")
    exe = out/"eon-test"
    flags = shlex.split(subprocess.check_output(["pkg-config","--cflags","--libs","jsoncpp","yaml-cpp"], text=True))
    sources = [p for p in sorted(SRC.glob("*.cpp")) if p.name!="config.cpp"]
    subprocess.run(["c++","-std=c++17","-O3","-DNDEBUG","-I",ROOT/"include","-I",SRC,
                    *sources,isolated,*flags,"-o",exe], check=True)
    manifest = dict(before=BEFORE, after=AFTER, original_sha256=sha256(original.encode()).hexdigest(),
                    isolated_sha256=sha256(isolated.read_bytes()).hexdigest(),
                    executable_sha256=sha256(exe.read_bytes()).hexdigest())
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf8")
    print(exe)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    build(parser.parse_args().out)
