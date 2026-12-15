"""Native two-storage analytic bootstrap tests. No third-party packages."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def check(exe, example):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"job.yaml"
        base = Path(example).read_text(encoding="utf8").replace("3.3333333333333335", "4.0")
        base = base.replace("weight: 1.0, role: training", "weight: 4.0, role: training")

        def run(source=base, count="100", seed="5489", code=0, extra=(), progress=()):
            path.write_text(source, encoding="utf8")
            proc = subprocess.run([exe, "--bootstrap", str(path), ".04", count, seed, *extra],
                                  capture_output=True, text=True, check=False)
            if proc.returncode != code:
                raise AssertionError((proc.returncode, proc.stderr, proc.stdout[-800:]))
            for message in progress:
                assert message in proc.stderr, proc.stderr
            return json.loads(proc.stdout)["bootstrap"] if code != 1 else None

        b = run()
        assert b["status"] == "complete" and len(b["samples"]) == 100
        assert run(base.replace("target: 10.0", "target: 101.0")) == b
        cache = Path(tmp)/"resume test"
        assert run(extra=("4", str(cache)), progress=("100/100 computed",)) == b
        # Model an interruption after 32 committed samples and an orphan staging file.
        for block in cache.glob("*.block"):
            if int(block.stem.split("-")[1]) >= 32:
                block.unlink()
        (cache/"bootstrap-32.block.part-orphan").mkdir()
        assert run(extra=("2", str(cache)), progress=("32/100 restored", "48/100 computed")) == b
        assert run(extra=("1", str(cache)), progress=("100/100 restored",)) == b
        run(seed="42", extra=("2", str(cache)), code=1, progress=("another run",))
        run(base+"\n# changed job\n", extra=("2", str(cache)), code=1, progress=("another run",))
        with (cache/"bootstrap-16.block").open("ab") as out:
            out.write(b"0")
        run(extra=("2", str(cache)), code=1, progress=("checksum mismatch",))
        for workers in ("0", "17", "2.5"):
            run(extra=(workers,), code=1)
        assert run(seed="42")["samples"] != b["samples"]
        # Standard MT19937 seed 5489, first two 32-bit outputs. Pressure
        # equals 20/(3+2 exp(z)), giving an independent nonlinear inverse.
        u, v = [(i+.5)/2**32 for i in (3499211612, 581869302)]
        p = 4+.02*math.sqrt(-2*math.log(u))*math.cos(2*math.pi*v)
        expected = math.log((20/p-3)/2)
        assert math.isclose(b["samples"][0][0], expected, abs_tol=1e-7)
        col = sorted(row[0] for row in b["samples"])
        q = b["intervals"][0]
        assert q["bound_hits"] == 0
        assert math.isclose(q["lower"], .525*col[2]+.475*col[3])
        assert math.isclose(q["median"], (col[49]+col[50])/2)
        assert math.isclose(q["upper"], .475*col[96]+.525*col[97])
        failed = run(base+"\noptions: {max_evaluations: 1}\n", code=2)
        assert failed["status"] == "refit_failed" and failed["intervals"] is None
        assert not failed["samples"]
        assert run(base+"\noptions: {max_evaluations: 1}\n", code=2, extra=("3",)) == failed
        edge = run(base.replace("lower: -0.7", "lower: 0.0"), code=2)
        assert edge["status"] == "baseline_unavailable" and edge["intervals"] is None
        for count, seed in (("99", "1"), ("2001", "1"), ("100", "-1"), ("100", "4294967296")):
            run(count=count, seed=seed, code=1)


if __name__ == "__main__":
    check(*sys.argv[1:])
