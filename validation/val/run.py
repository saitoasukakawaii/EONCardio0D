"""Run the pure 0D validation suite. Strict mode returns 2 for unresolved paper gaps."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--eon", type=Path, default=ROOT/"build/eon-cardio0d")
    p.add_argument("--out", type=Path, default=ROOT/"results/val")
    p.add_argument("--numerical-only", action="store_true")
    args = p.parse_args()
    eon, out = args.eon.resolve(), args.out.resolve()
    waves = out/"literature/waves"
    out.mkdir(parents=True, exist_ok=True)
    # A failed rerun must not leave a previous acceptance verdict.
    (out/"acceptance.csv").unlink(missing_ok=True)
    commands = [
        (HERE.parent/"literature/run.py", "--eon", eon, "--out", out/"literature", "--independent"),
        (HERE/"ks_audit.py", "--eon", eon, "--out", out/"ks"),
        (HERE/"sharma_audit.py", "--eon", eon, "--out", out),
        (HERE/"contacts.py", "--waves", waves, "--eon", eon, "--out", out),
        (HERE/"stiff.py", "--waves", waves, "--out", out),
        (HERE/"curves.py", "--waves", waves, "--out", out)]
    for cmd in commands:
        subprocess.run([sys.executable, "-B", *cmd], check=True)
    strict = [] if not args.numerical_only else ["--numerical-only"]
    return subprocess.call([sys.executable, "-B", HERE/"accept.py", "--out", out, *strict])


if __name__ == "__main__":
    raise SystemExit(main())
