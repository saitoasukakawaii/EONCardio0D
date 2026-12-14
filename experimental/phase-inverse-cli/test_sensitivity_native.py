"""One synthetic equilibrium diagnostic, not a literature replay or inverse fit."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from analyze_sensitivity import analyze, decode
from test_cli import analytic_job


def main():
    exe = str(Path(sys.argv[1]).resolve(strict=True))
    job = analytic_job()
    # p(z) = 20 / (2 exp(z) + 3), evaluated at z=0.
    # The training weight 4 gives sqrt(4) * dp/dz = -3.2.
    job["observations"][0]["weight"] = 4.0
    job["observations"][1]["target"] = 1e6
    job["observations"][1]["weight"] = 1e6
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "job.json"
        path.write_text(json.dumps(job), encoding="utf-8")
        proc = subprocess.run([exe, "--sensitivity", str(path)],
                              capture_output=True, timeout=60)
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    report = decode(proc.stdout)
    assert report["optimizer_executed"] is False
    assert report["evaluation_point"] == "job_initial_coordinates"
    assert len(report["variables"]) == 1 and report["variables"][0]["z"] == 0
    assert [o["id"] for o in report["training_observations"]] == ["fit_pressure"]
    assert math.isclose(report["training_observations"][0]["predicted"], 4.0,
                        rel_tol=1e-8, abs_tol=1e-9)
    np.testing.assert_allclose(report["weighted_jacobian"], [[-3.2]],
                               rtol=1e-7, atol=1e-9)
    assert report["data_rank"]["rank"] == 1
    result = analyze(report, sigma_scale=2.0)
    np.testing.assert_allclose(result["covariance_z"], [[4.0 / 3.2**2]],
                               rtol=2e-7, atol=1e-9)
    assert analyze(report)["covariance_z"] is None
    print("Native initial-coordinate Jacobian, holdout isolation, independent SVD and conditional covariance passed")


if __name__ == "__main__":
    main()
