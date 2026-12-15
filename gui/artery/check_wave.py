"""Native endpoint signs, integration of a knot inside an interval, invalid inputs."""
import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def check(exe):
    graph = json.loads((Path(__file__).resolve().parents[1] / "static/multiscale-imported_tree.json").read_text())
    config = next(n["params"]["config"] for n in graph["nodes"] if n["type"] == "Network1D")
    doc = {"config": config, "steps": 4, "duration": .004, "waves": [
        {"node": 1, "kind": "flow", "samples": [[0, 0], [.0005, 1e-6], [.004, 1e-6]]},
        {"node": 3, "kind": "pressure", "samples": [[0, 10000], [.004, 10004]]}]}
    with tempfile.TemporaryDirectory() as folder:
        def run(ok):
            (Path(folder) / "waves.json").write_text(json.dumps(doc))
            result = subprocess.run([exe, "--tree-wave"], cwd=folder, timeout=15)
            assert (result.returncode == 0) == ok
            if ok:
                return list(csv.DictReader((Path(folder) / "ports.csv").read_text().splitlines()))
        rows = run(True)
        assert len(rows) == 4
        for i, row in enumerate(rows):
            assert abs(float(row["volume_residual_m3"])) < 1e-12
            assert math.isclose(float(row["n1_m3_s"]), 1e-6 if i else .75e-6, abs_tol=1e-14)
            assert abs(float(row["n3_Pa"])-(10000.5+i)) < 1e-5
        doc["waves"][0]["node"], doc["waves"][1]["node"] = 3, 1
        assert math.isclose(float(run(True)[0]["n3_m3_s"]), .75e-6, abs_tol=1e-14)
        doc["waves"][0]["samples"].pop()
        run(False)
        doc["waves"].pop(0)
        run(False)


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
