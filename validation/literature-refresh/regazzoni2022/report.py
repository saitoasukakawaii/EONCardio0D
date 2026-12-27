"""Render an offline evidence page, including direct solver replays."""
import argparse
import json
from pathlib import Path

import numpy as np

from audit_regazzoni import archive, figures
from common import PANELS, ROOT, check, grid, read
from infer import with_start
from loop import evaluate, execute, solution


def records(file):
    def value(raw):
        try:
            return float(raw)
        except ValueError:
            return raw or None
    return [{k: value(x) for k, x in row.items()} for row in read(ROOT/(file+".csv"))]


def curves(exe, key, phase):
    fixed = key == "window"
    path = ROOT/("explore/inferred.json" if fixed else "steady/"+key+".json")
    model = json.loads(path.read_text(encoding="utf-8"))
    resistance, init, timing = {}, {}, {}
    for item in model["modules"]:
        k = item["name"]
        if item["type"] == "RCL":
            resistance[k] = item["R"]
            init[k], init["Q_"+k] = item["Vinit"], item["Qinit"]
        elif item["type"] == "Chamber":
            init[k] = item["Vinit"]-item["V0"]
            timing[k] = tuple(item[x] for x in ("start", "rise", "fall"))
    rep, data = execute(exe, model, "--energy")
    energy = rep["energy"]
    check(energy["max_cumulative_error_j"] < 1.e-5, key+" energy")
    if fixed:
        y = evaluate(*with_start(data, init, timing), resistance)
    else:
        check(rep["converged"], key+" convergence")
        y = evaluate(*solution(data, key == "table_literal"), resistance)
        y = {k: np.interp(phase, np.arange(len(a)+1)/len(a), np.r_[a[-1], a])
             for k, a in y.items()}
    details = dict(duration=energy["duration_s"], work=energy["active_j"],
                   error=energy["balance_error_j"], change=energy["stored_change_j"],
                   loss=energy["loss_j"], stage=energy["max_stage_error_w"],
                   n=energy["evaluations"], resistance=resistance, timing=timing,
                   hr=model["hr"], cycles=rep.get("cycles"))
    check(all(len(a) == 834 and np.isfinite(a).all() for a in y.values()), key+" curves")
    return dict(curves=y, details=details)


def build(exe, trace, out):
    figures(trace)
    archive()
    t, d = grid()
    frame = records("figure/axes")[0]["frame_s"]
    phase = np.asarray(t)/frame
    cases = {k: curves(exe, k, phase)
             for k in ("window", "table_forward", "table_literal", "inferred")}
    rows = {name.split("/")[-1]: records(name) for name in (
        "measurements/balance", "measurements/vessels", "explore/prediction",
        "explore/forward", "explore/steps", "steady/history", "steady/daily", "steady/shape",
        "ks/interfaces", "ks/peaks")}
    rows["observed"] = records("measurements/daily")
    source = dict(rows=rows, times=t, panels=PANELS, raw=d, frame=frame, cases=cases)
    encoded = json.dumps(source, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
                         default=lambda arr: arr.tolist()).replace("<", r"\u003c")
    template = (ROOT/"report.html").read_text(encoding="utf-8")
    script = (ROOT/"report.js").read_text(encoding="utf-8")
    text = template.replace("/*SCRIPT*/", script).replace("/*DATA*/", encoded)
    with out.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    args = parser.parse_args()
    build(args.exe.resolve(), args.trace.resolve(), args.out)
