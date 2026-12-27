"""Locate the volume-domain exit in the fixed-resistance experiment."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import tempfile

from scipy.integrate import solve_ivp

from common import ROOT, T, check, run, save_case, write
from reference import system


def event(cfg, method):
    initial, rhs = system(90, cfg)
    layers = [d for d in cfg["modules"] if d["type"] == "CoronaryLayer"]
    check(all(d["resistance"] == "fixed" for d in layers), "fixed ablation")
    keys = ["V_"+layer["name"]+"."+k for layer in layers for k in ("a", "v")]

    def limit(t, x):
        state = rhs(t, x, True)
        return min(state[k] for k in keys)

    limit.terminal = True
    limit.direction = -1
    ref = solve_ivp(rhs, (0, 320*T), initial, method=method, rtol=1.e-9, atol=1.e-11,
                    max_step=.002, events=limit)
    check(ref.success and ref.status == 1, "boundary not found")
    hit = float(ref.t[-1])
    y = rhs(hit, ref.y[:, -1], True)
    key = min(keys, key=y.get)
    rate = y["Q_Endo.mid"]-y["Q_Endo.out"]
    check(key == "V_Endo.v" and rate < 0, "unexpected exit")
    return dict(method=method, time_s=hit, beat=1+int(hit/T), phase_s=hit % T,
                field=key, slope_ml_s=float(rate), q_ml_s=float(y["Q_Zpa"]),
                pressure_mmhg=float(y["P_Endo.v"]), venous_mmhg=float(y["P_PenV"]))


def bracket(exe, temp, cfg, count, hit):
    dt = T/count
    end = math.floor(hit/dt)
    plan = {k: cfg[k] for k in ("hr", "integrator", "modules")}
    plan.update(total_steps=end, sample_every=end, duration_s=end*dt)
    _, rows = run(exe, save_case(temp, "prior", plan), temp/"out")
    v = rows[-1]["V_Endo.v"]
    check(v > 0, "last admissible end state")
    plan.update(total_steps=end+1, sample_every=end+1, duration_s=(end+1)*dt)
    p = subprocess.run([exe, save_case(temp, "next", plan), "--out", temp/"out"],
                       text=True, capture_output=True, timeout=240)
    check(p.returncode == 1 and "Nonpositive effective volume in Endo" in p.stderr,
          f"unexpected native bracket at {count} {v} {p.stderr}")
    return dict(n=count, before_s=end*dt, rejected_end_s=(end+1)*dt, before_ml=v,
                interval_s=dt, exit_code=p.returncode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--folder", type=Path, default=ROOT/"loop")
    args = parser.parse_args()
    cfg = json.loads((args.folder/"cases/fixed_90.json").read_text(encoding="utf-8"))
    refs = [event(cfg, m) for m in ("LSODA", "Radau")]
    check(abs(refs[1]["time_s"]-refs[0]["time_s"]) < 1.e-6, "independent event timing")
    write(args.folder/"event.csv", refs)
    print(refs, flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        write(args.folder/"bracket.csv",
              (bracket(args.exe.resolve(), Path(tmp), cfg, k*cfg["steps_per_cycle"], refs[1]["time_s"])
               for k in (1, 2)))


if __name__ == "__main__":
    main()
