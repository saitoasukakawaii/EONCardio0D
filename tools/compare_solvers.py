"""Compare CLI exits, waveforms and summaries for two builds on one platform."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(exe, case):
    with tempfile.TemporaryDirectory() as folder:
        command = [exe, case, "--out", folder]
        if case.parent.name != "cuff":
            command.append("--diagnostics")
        p = subprocess.run(command, capture_output=True)
        if p.returncode not in (0, 2):
            raise RuntimeError(f"{case}: {p.stderr.decode(errors='replace')}")
        result = {"exit": p.returncode}
        for suffix in (".csv", ".json"):
            path = Path(folder) / (case.stem + suffix)
            if suffix == ".json" and path.read_bytes() != p.stdout:
                raise RuntimeError(f"{case}: stdout differs from saved summary")
            result[suffix] = hashlib.sha256(path.read_bytes()).hexdigest()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--reference", type=Path, help="compare against a previous JSON report")
    args = parser.parse_args()
    cases = [*ROOT.glob("examples/**/*.yaml"), *ROOT.glob("examples/**/*.json"),
             *ROOT.glob("validation/mynard/*.yaml")]
    report = {p.relative_to(ROOT).as_posix(): run(args.exe.resolve(), p) for p in sorted(cases)}
    print(json.dumps(report, indent=2))
    if args.reference:
        before = json.loads(args.reference.read_text(encoding="utf-8"))
        changed = [key for key in before.keys() | report.keys() if before.get(key) != report.get(key)]
        if changed:
            raise SystemExit("Changed results: " + ", ".join(sorted(changed)))


if __name__ == "__main__":
    main()
