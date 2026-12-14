"""Targeted CLI contract; analytic equilibrium, not literature validation."""
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


def invoke(exe, text, expected):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "job.yaml"
        path.write_text(text, encoding="utf-8")
        proc = subprocess.run([exe, str(path)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == expected, (proc.returncode, proc.stdout, proc.stderr)
    if expected == 1:
        assert not proc.stdout.strip(), proc.stdout
        assert proc.stderr.strip(), "invalid job needs diagnostic"
        return None
    return json.loads(proc.stdout)


def analytic_job():
    return {
        "schema_version": 1, "inventory_ml": 20.0, "scheme": "trapezoidal",
        "nodes": ["a", "b"],
        "branches": [{"name": "ab", "from": "a", "to": "b",
                      "resistance": 2.0, "forward_only": False}],
        "phases": [{"name": "resting", "duration_s": 1.0, "steps": 40,
                    "storage": [{"node": "a", "compliance": 2.0, "reference_volume": 0.0},
                                {"node": "b", "compliance": 3.0, "reference_volume": 0.0}],
                    "open_branches": ["ab"]}],
        "variables": [{"kind": "compliance", "name": "a", "phase": "*", "scale": 1.0,
                       "lower": -0.7, "upper": 0.7, "initial": 0.0, "prior": 0.0, "penalty": 0.0}],
        "observations": [
            {"id": "fit_pressure", "phase": "resting", "step": 0, "kind": "pressure",
             "name": "a", "target": 20.0/6.0, "weight": 1.0, "role": "training"},
            {"id": "check_volume", "phase": "resting", "step": 40, "kind": "volume",
             "name": "a", "target": 10.0, "weight": 1.0, "role": "holdout"},
            {"id": "check_transport", "phase": "resting", "step": 20, "kind": "transport",
             "name": "ab", "target": 0.0, "weight": 1.0, "role": "holdout"}],
    }


def verify_fit(fit):
    assert fit["converged"] and fit["status"] == "converged"
    assert abs(fit["coordinates"][0] - math.log(1.5)) < 2e-6
    assert abs(fit["fitted_model"]["phases"][0]["storage"][0]["compliance"] - 3.0) < 1e-5
    assert fit["data_loss"] < 1e-12 and fit["regularization_loss"] == 0
    assert fit["projected_gradient_inf"] <= 1e-8
    assert fit["evaluations"] >= fit["iterations"] + 1
    history = fit["objective_history"]
    assert len(history) == fit["iterations"] + 1
    assert all(b < a for a, b in zip(history, history[1:]))
    assert abs(fit["observations"][0]["predicted"] - 20.0/6.0) < 1e-6
    assert abs(fit["observations"][1]["predicted"] - 10.0) < 1e-5
    assert abs(fit["observations"][2]["predicted"]) < 1e-9


def main():
    exe, example = sys.argv[1:]
    yaml = Path(example).read_text(encoding="utf-8")
    verify_fit(invoke(exe, yaml, 0))
    job = analytic_job()
    verify_fit(invoke(exe, json.dumps(job), 0))
    different = copy.deepcopy(job)
    different["scheme"] = "backward_euler"
    different["observations"][1]["target"] = 1000
    different["observations"][1]["weight"] = 1e6
    fit = invoke(exe, json.dumps(different), 0)
    verify_fit(fit)
    assert abs(fit["observations"][1]["residual"] + 990) < 1e-5
    limited = copy.deepcopy(job)
    limited["options"] = {"max_evaluations": 1}
    stopped = invoke(exe, json.dumps(limited), 2)
    assert not stopped["converged"] and stopped["status"] == "evaluation_limit"
    assert stopped["coordinates"] == [0.0] and stopped["evaluations"] == 1
    invalid = [
        yaml + "\nschema_version: 1\n",
        yaml.replace("inventory_ml: 20.0", 'inventory_ml: "20.0"'),
        yaml + "\nunknown: 42\n",
        yaml.replace("schema_version: 1", "schema_version: 2"),
        yaml + "\n---\n{}",
    ]
    for field, value in [("step", 41), ("name", "missing"), ("weight", -1), ("role", "unknown")]:
        bad = copy.deepcopy(job)
        bad["observations"][0][field] = value
        invalid.append(json.dumps(bad))
    bad = copy.deepcopy(job)
    bad["observations"][0]["role"] = "holdout"
    invalid.append(json.dumps(bad))
    bad = copy.deepcopy(job)
    bad["variables"].append(copy.deepcopy(bad["variables"][0]))
    invalid.append(json.dumps(bad))
    bad = copy.deepcopy(job)
    bad["phases"][0]["storage"].pop()
    invalid.append(json.dumps(bad))
    for text in invalid:
        invoke(exe, text, 1)
    print("analytic YAML/JSON recovery, BE holdout isolation, evaluation budget, "
          f"{len(invalid)} strict invalid jobs passed")


if __name__ == "__main__":
    main()
