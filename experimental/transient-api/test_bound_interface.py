"""Short analytic feedback CLI contract test; no historical long replay."""
import argparse
import csv
import json
import math
from pathlib import Path
from test_interface import run

ROOT = Path(__file__).resolve().parent

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--exe", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    case = ROOT / "cases/bound_feedback.yaml"
    m, rows = run(a.exe, case, a.out / "valid")
    assert m["backend"] == "bound_feedback_be" and len(rows) == 17
    assert len(m["nodes"]) == 2 and len(m["branches"]) == 1
    units = {c["name"]: c["unit"] for c in m["channels"]}
    assert units["feedback_r_applied"] == "1"
    assert units["feedback_v_applied"] == "mL"
    assert units["feedback_r_filtered"] == "mmHg"
    err = 0.
    for i, r in enumerate(rows):
        t = float(r["time_s"])
        assert t == i / 8
        assert float(r["control_tick_count"]) == i
        f = 1 - math.exp(-max(0., t - .375) / .5)
        err = max(err, abs(float(r["feedback_r_applied"]) - (1 + f)),
                  abs(float(r["feedback_v_applied"]) - (5 - 2*f)))
        assert abs(float(r["V_A"]) - 10 - float(r["I_feed"])) < 1e-7
    assert err < 1e-12, err
    with (a.out / "valid/events.csv").open(newline="") as f:
        events = list(csv.DictReader(f))
    assert len(events) == m["event_count"] == 2
    assert all(e["kind"] == "phase_reset" and e["subject"] == "heart" for e in events)
    assert all(abs(float(e["time_s"]) - (i+1)) < 1e-11 for i,e in enumerate(events))
    source = case.read_text()
    for name, old, new in [
        ("bad_kind", "kind: resistance_scale", "kind: unknown"),
        ("bad_sensor", "sensor: S", "sensor: Missing"),
        ("bad_controls", "max_dt: 0.01", "max_dt: 0.2"),
        ("bad_name", "name: r,", "name: r-bad,"),
        ("unknown_binding_field", "gain: 0.05", "gain: 0.05, extra: 1"),
        ("budget", "max_dt: 0.01", "max_dt: 0.01, attempt_budget: 1"),
    ]:
        bad = a.out / (name + ".yaml")
        bad.write_text(source.replace(old,new,1))
        run(a.exe,bad,a.out/name,success=False)
    report = {"scope":"short named feedback CLI and exact event output, not paper acceptance",
              "analytic_command_error":err,"samples":len(rows),"events":len(events),
              "invalid_requests_rejected":6,"max_balance_error_ml":m["max_balance_error_ml"]}
    (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("EON_BOUND_INTERFACE_REPORT "+json.dumps(report))

if __name__ == "__main__":
    main()
