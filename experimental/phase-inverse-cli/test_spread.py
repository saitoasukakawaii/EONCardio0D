"""Independent two-reservoir oracle for --uncertainty."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def run(exe, example):
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp)/"equilibrium.yaml"
        source = Path(example).read_text(encoding="utf8")
        def execute(text, sigma="0.2", code=0):
            job.write_text(text, encoding="utf8")
            args = [exe, str(job)] if sigma is None else [exe, "--uncertainty", str(job), sigma]
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            if result.returncode != code:
                raise AssertionError((args, result.stderr, result.returncode))
            return json.loads(result.stdout) if code == 0 else None

        plain = execute(source, None)
        report = execute(source)
        local = report.pop("local_uncertainty")
        assert report == plain and local["status"] == "local_gaussian"
        c = 2*math.exp(report["coordinates"][0])
        assert math.isclose(local["sd_z"][0], .2*(c+3)**2/(20*c), rel_tol=1e-7)
        for bad in ("0", "-1", "nan", "1a"):
            execute(source, bad, 1)

        # At z=0 pressure=4, one observation for two unknowns. The holdout
        # carries a nonzero weight and must never supply a second direction.
        line = next(s for s in source.splitlines() if "kind: compliance" in s)
        pair = source.replace(line, line+"\n"+line.replace("name: a,", "name: b,"))
        pair = pair.replace("3.3333333333333335", "4.0")
        flat = execute(pair)["local_uncertainty"]
        assert flat["status"] == "rank_deficient" and flat["sd_z"] is None
        ridge = pair.replace("penalty: 0.0", "penalty: 0.25")
        u = execute(ridge)["local_uncertainty"]
        assert u["data_rank"]["rank"] == 1 and u["augmented_rank"]["rank"] == 2
        a, b, off = 1.6**2+.25, 2.4**2+.25, 1.6*2.4
        for actual, numerator in zip(u["sd_z"], (b, a)):
            assert math.isclose(actual, .2*math.sqrt(numerator/(a*b-off**2)), rel_tol=1e-7)
        edge = execute(ridge.replace("lower: -0.7", "lower: 0.0"))["local_uncertainty"]
        assert edge["status"] == "active_bound" and edge["sd_z"] is None


if __name__ == "__main__":
    run(*sys.argv[1:])
