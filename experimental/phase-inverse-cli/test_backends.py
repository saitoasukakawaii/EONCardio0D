"""Backend dispatch/receipt regression for the real phase inverse CLI."""
import copy
import json
import math
import subprocess
import sys

from test_cli import analytic_job, invoke, verify_fit


def capabilities(exe):
    proc = subprocess.run([exe, "--capabilities"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def verify_solution(fit, backend):
    assert fit["backend"] == backend
    assert fit["converged"] and fit["stationary"] and fit["status"] == "converged"
    assert abs(fit["coordinates"][0] - math.log(1.5)) < 2e-6
    assert fit["data_loss"] < 1e-12
    assert fit["projected_gradient_inf"] <= fit["gradient_tolerance"]
    assert abs(fit["observations"][0]["predicted"] - 20.0/6.0) < 1e-6
    assert abs(fit["observations"][1]["predicted"] - 10.0) < 1e-5
    assert abs(fit["observations"][2]["predicted"]) < 1e-9


def main():
    exe, flag = sys.argv[1:]
    enabled = flag == "ON"
    caps = capabilities(exe)
    assert caps["schema_version"] == 1
    assert caps["backends"] == {"native_adjoint": True, "eonopt_pattern": enabled,
                                "eonopt_trust": enabled}
    job = analytic_job()
    default = invoke(exe, json.dumps(job), 0)
    verify_fit(default)
    assert default["backend"] == "native_adjoint" and default["stationary"]
    job["backend"] = "native_adjoint"
    assert invoke(exe, json.dumps(job), 0) == default

    unknown = copy.deepcopy(job)
    unknown["backend"] = "unsupported"
    invoke(exe, json.dumps(unknown), 1)
    invalid = copy.deepcopy(job)
    invalid["options"] = {"max_actions": 1}
    invoke(exe, json.dumps(invalid), 1)

    for backend in ("eonopt_pattern", "eonopt_trust"):
        case = analytic_job()
        case["backend"] = backend
        if not enabled:
            invoke(exe, json.dumps(case), 1)
            continue
        case["options"] = {"gradient_tolerance": 1e-7}
        if backend == "eonopt_pattern":
            case["options"]["step_tolerance"] = 1e-9
        else:
            case["options"]["cg_relative_tolerance"] = 1e-10
        for scheme in ("backward_euler", "trapezoidal"):
            case["scheme"] = scheme
            fit = invoke(exe, json.dumps(case), 0)
            verify_solution(fit, backend)
            assert fit["objective_history"] is None and fit["invalid_trials"] is None
            assert fit["last_invalid_trial"] is None
            assert fit["evaluations"] > 0
            if backend == "eonopt_pattern":
                assert fit["iterations"] is None
                assert fit["optimizer"]["mesh_converged"]
                assert fit["optimizer"]["stop"] == "mesh_converged"
            else:
                assert fit["optimizer"]["stop"] == "stationary"
                assert fit["optimizer"]["curvature_actions"] > 0
                assert fit["optimizer"]["training_data_rank"]["rank"] == 1
            noisy_holdout = copy.deepcopy(case)
            noisy_holdout["observations"][1]["target"] = 1000.0
            noisy_holdout["observations"][1]["weight"] = 1e6
            held = invoke(exe, json.dumps(noisy_holdout), 0)
            assert held["coordinates"] == fit["coordinates"]
            assert held["gradient"] == fit["gradient"]
            assert held["evaluations"] == fit["evaluations"]
            assert abs(held["observations"][1]["residual"] + 990.0) < 1e-5

        limited = copy.deepcopy(case)
        limited["options"]["max_evaluations"] = 1
        stopped = invoke(exe, json.dumps(limited), 2)
        assert stopped["backend"] == backend
        assert stopped["status"] == "evaluation_limit" and not stopped["converged"]
        assert stopped["coordinates"] == [0.0] and stopped["evaluations"] == 1
        wrong = copy.deepcopy(case)
        wrong["options"]["max_backtracks"] = 1
        invoke(exe, json.dumps(wrong), 1)

    if enabled:
        coarse = analytic_job()
        coarse["backend"] = "eonopt_pattern"
        coarse["options"] = {"gradient_tolerance": 1e-7, "initial_step": .5,
                             "step_tolerance": .3}
        result = invoke(exe, json.dumps(coarse), 2)
        assert result["status"] == "mesh_nonstationary"
        assert result["optimizer"]["mesh_converged"] and not result["stationary"]
        assert not result["converged"]
        budget = analytic_job()
        budget["backend"] = "eonopt_trust"
        budget["options"] = {"max_actions": 1}
        result = invoke(exe, json.dumps(budget), 2)
        assert result["status"] == "action_limit" and not result["converged"]
        assert result["optimizer"]["curvature_actions"] == 1
        assert result["coordinates"] == [0.0] and result["evaluations"] == 1
        oversized = analytic_job()
        oversized["backend"] = "eonopt_trust"
        original = oversized["observations"][0]
        for i in range(16):
            row = copy.deepcopy(original)
            row["id"] = f"extra_{i}"
            oversized["observations"].append(row)
        invoke(exe, json.dumps(oversized), 1)
    print(f"phase inverse backend dispatch: EONOpt enabled={enabled}, PASS")


if __name__ == "__main__":
    main()
