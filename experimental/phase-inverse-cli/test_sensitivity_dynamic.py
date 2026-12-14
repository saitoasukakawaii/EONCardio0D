"""Independent scalar two-storage, two-phase periodic sensitivity oracle.

No Cardio0D forward or adjoint kernel is imported by the oracle. Only the
native diagnostic under test is executed, never the optimizer.
"""
import cmath
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from analyze_sensitivity import analyze, decode

RTOL = 2e-7
ATOL = 2e-8
SIGMA = 1.7


def job_for(scheme):
    def storage(ca, cb, va, vb):
        return [{"node": "a", "compliance": ca, "reference_volume": va},
                {"node": "b", "compliance": cb, "reference_volume": vb}]

    def var(kind, name, phase, scale, initial):
        return dict(kind=kind, name=name, phase=phase, scale=scale,
                    lower=-0.5, upper=0.5, initial=initial, prior=0.0, penalty=0.0)

    job = dict(schema_version=1, inventory_ml=20.0, scheme=scheme, nodes=["a", "b"],
               branches=[dict(name="ab", **{"from": "a", "to": "b"},
                              resistance=2.2, forward_only=False)],
               phases=[dict(name="first", duration_s=0.48, steps=8,
                            storage=storage(2.0, 3.0, 1.0, 1.5), open_branches=["ab"]),
                       dict(name="second", duration_s=0.64, steps=8,
                            storage=storage(3.5, 1.8, 1.6, 2.0), open_branches=["ab"])],
               variables=[var("resistance", "ab", "*", 0.6, 0.23),
                          var("compliance", "a", "first", 1.2, -0.15),
                          var("reference_volume", "b", "second", 0.8, 0.35)],
               observations=[])
    for phase in job["phases"]:
        for step in (0, 4, 8):
            for kind, name in (("pressure", "a"), ("volume", "b"),
                               ("flow", "ab"), ("transport", "ab")):
                i = len(job["observations"])
                job["observations"].append(dict(
                    id=f"row_{i}", phase=phase["name"], step=step, kind=kind,
                    name=name, target=0.0, weight=(0.0, 0.25, 1.0, 4.0, 2.0)[i % 5],
                    role="training"))
    # Insert a high-weight holdout in the middle of the original row order.
    job["observations"].insert(7, dict(id="excluded", phase="second", step=4,
                                    kind="pressure", name="a", target=1e6,
                                    weight=1e6, role="holdout"))
    return job


def oracle(job, z):
    """Solve scalar affine recurrence on fixed total volume, not a native replay.

    x=V_a, q=(1/C_a+1/C_b)(x-x_eq)/R. Each theta step maps
    x_next=x_eq+rho*(x-x_eq). The composed scalar map fixes the
    periodic start volume exactly; the sole branch's cumulative
    signed transport is x_start-x by conservation.
    """
    volume = job["inventory_ml"]
    theta = 1.0 if job["scheme"] == "backward_euler" else 0.5
    scales = [v["scale"] for v in job["variables"]]
    resistance = job["branches"][0]["resistance"] * cmath.exp(scales[0] * z[0])
    phases = []
    A, B = 1.0, 0.0
    for ph in job["phases"]:
        sa, sb = ph["storage"]
        ca, cb = sa["compliance"], sb["compliance"]
        va, vb = sa["reference_volume"], sb["reference_volume"]
        if ph["name"] == "first":
            ca *= cmath.exp(scales[1] * z[1])
        else:
            vb += scales[2] * z[2]
        s = 1.0 / ca + 1.0 / cb
        eq = (va / ca + (volume - vb) / cb) / s
        kdt = ph["duration_s"] / ph["steps"] * s / resistance
        rho = (1.0 - (1.0 - theta) * kdt) / (1.0 + theta * kdt)
        gain = rho ** ph["steps"]
        A, B = gain * A, gain * B + (1.0 - gain) * eq
        phases.append((ph, ca, cb, va, vb, eq, rho))
    x0 = B / (1.0 - A)
    x = x0
    samples = {}
    for ph, ca, cb, va, vb, eq, rho in phases:
        for step in range(ph["steps"] + 1):
            xx = eq + rho ** step * (x - eq)
            pa, pb = (xx - va) / ca, (volume - xx - vb) / cb
            samples[ph["name"], step] = dict(
                pressure=pa, volume=volume - xx, flow=(pa - pb) / resistance,
                transport=x0 - xx)
        x = eq + rho ** ph["steps"] * (x - eq)
    assert abs(x - x0) < 1e-10
    return np.asarray([samples[o["phase"], o["step"]][o["kind"]]
                       for o in job["observations"] if o["role"] == "training"])


def independent_data(job):
    z = np.array([v["initial"] for v in job["variables"]], dtype=float)
    rows = [o for o in job["observations"] if o["role"] == "training"]
    weight = np.sqrt([o["weight"] for o in rows])
    values = oracle(job, z)
    # Complex-step differentiation avoids finite-difference cancellation.
    # The scalar closed map is analytic for this unconstrained fixture.
    h = 1e-25
    columns = []
    for j in range(len(z)):
        perturbed = z.astype(complex)
        perturbed[j] += 1j * h
        columns.append(weight * oracle(job, perturbed).imag / h)
    jacobian = np.column_stack(columns)
    assert np.linalg.matrix_rank(jacobian) == len(z)
    assert np.all(np.isfinite(jacobian))
    assert np.max(np.abs(values.imag)) == 0.0
    return values.real, jacobian, rows


def invoke(exe, job, expected=0):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "job.json"
        path.write_text(json.dumps(job, allow_nan=False), encoding="utf-8")
        proc = subprocess.run([exe, "--sensitivity", str(path)],
                              capture_output=True, timeout=60)
    assert proc.returncode == expected, (proc.returncode, proc.stdout, proc.stderr)
    if expected:
        assert not proc.stdout.strip() and b"1-64 training observations" in proc.stderr
        return None
    return decode(proc.stdout)


def verify(exe, scheme):
    job = job_for(scheme)
    predicted, expected, rows = independent_data(job)
    native = invoke(exe, job)
    assert native["optimizer_executed"] is False
    assert native["evaluation_point"] == "job_initial_coordinates"
    assert native["scheme"] == scheme and native["adjoint_batches"] == 2
    assert [v["z"] for v in native["variables"]] == [v["initial"] for v in job["variables"]]
    assert [o["id"] for o in native["training_observations"]] == [o["id"] for o in rows]
    actual = np.array(native["weighted_jacobian"])
    actual_y = np.array([o["predicted"] for o in native["training_observations"]])
    assert actual.shape == (24, 3)
    assert np.all(actual[[o["weight"] == 0 for o in rows]] == 0.0)
    np.testing.assert_allclose(actual_y, predicted, rtol=RTOL, atol=ATOL)
    np.testing.assert_allclose(actual, expected, rtol=RTOL, atol=ATOL)
    analysis = analyze(native, sigma_scale=SIGMA)
    _, singular, vt = np.linalg.svd(expected, full_matrices=False)
    covariance = (vt.T * (SIGMA / singular)**2) @ vt
    assert analysis["rank"] == 3 and analysis["nullity"] == 0
    np.testing.assert_allclose(analysis["singular_values"], singular, rtol=RTOL, atol=ATOL)
    np.testing.assert_allclose(analysis["covariance_z"], covariance, rtol=1e-6, atol=ATOL)
    assert analyze(native)["covariance_z"] is None
    print(f"{scheme}: 24x3, rank=3, 2 batches; "
          f"prediction max abs error={np.max(np.abs(actual_y-predicted)):.9g}; "
          f"Jacobian max abs error={np.max(np.abs(actual-expected)):.9g}; "
          f"singular values={singular.tolist()}")


def main():
    exe = str(Path(sys.argv[1]).resolve(strict=True))
    for scheme in ("backward_euler", "trapezoidal"):
        verify(exe, scheme)
    oversized = job_for("trapezoidal")
    row = copy.deepcopy(oversized["observations"][1])
    oversized["observations"] = [dict(row, id=f"over_{i}", role="training")
                                 for i in range(65)]
    invoke(exe, oversized, expected=1)
    print("Explicit 65-training-row rejection passed (before solve).")


if __name__ == "__main__":
    main()
