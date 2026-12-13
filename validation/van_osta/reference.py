"""Independent, bounded-memory driver for CircAdapt 2409. See README for terms."""
import argparse
import csv
import hashlib
import importlib.metadata
import math
import multiprocessing
from pathlib import Path
import runpy
import tempfile
import urllib.request

import numpy as np
import circadapt


UPSTREAM = ("https://raw.githubusercontent.com/CircAdapt/"
            "VanOsta2024NumericalCredibilityAssessment/"
            "96a0d5649f068992f74df40ab0961169632e29fb/_stability_functions.py")
DIGEST = "67a07333a27afc423613d95feb1becce3c25c0ef98fbb86d289d31487a6cebd0"


def initialize(path):
    global set_parameters
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected parameter mapping")
    set_parameters = runpy.run_path(str(path))["setX"]


def simulate(parameters, pfc, ms):
    model = circadapt.VanOsta2024("adams_moulton")
    model.set("Solver.order", 2)
    model.set("Model.PFC.is_active", pfc)
    model.set("Solver.dt", ms / 1000)
    model.set("Solver.dt_export", max(ms, 1.0) / 1000)
    model.set("Model.Peri.TriSeg.thresh_F", 1e-3 if ms == 0.1 else 1e-1)
    if ms != 0.1:
        model.set("Model.PFC.fac", 1)
    set_parameters(model, parameters)
    beats = 250 if pfc else 100
    errors, traces, last_la = [], [], None
    for _ in range(beats):
        try:
            model.run(1)
        except circadapt.ModelCrashed:
            break
        sigma = 1000 * abs(model.get("Model.PFC.error_q_std", float))
        ratio = model.get("Model.PFC.error_q_q0", float) - 1 if pfc else 0
        trace = np.array([model["Solver"]["t"],
                          model["Cavity"]["V"][:, "cLv"] * 1e6,
                          model["Cavity"]["p"][:, "cLv"] / 133])
        last_la = float(np.mean(model["Cavity"]["p"][:, "La"]) / 133)
        if not np.isfinite(trace).all() or not math.isfinite(sigma + ratio + last_la):
            break
        traces.append(trace)
        errors.append(math.hypot(sigma, ratio))
    return np.asarray(errors), traces, last_la


def evaluate(task):
    case, parameters, pfc = task
    beats = 250 if pfc else 100
    # The article's dashed threshold lies between samples in the authors' grid.
    grid = 10.0 ** np.linspace(-4, 3, 89)
    mark = 1e-2 if pfc else 1e-1
    rows = []
    fine = None
    for ms in (0.1, 1.0, 2.0, 5.0):
        errors, traces, last_la = simulate(parameters, pfc, ms)
        complete = len(errors) == beats
        if ms == 0.1 and complete:
            fine = traces[-1]
        for threshold in sorted({1e-4, mark, *grid[np.argsort(abs(np.log10(grid/mark)))[:2]]}):
            # Figure 4/5 beat axis in upstream code is a zero-based index.
            hits = np.flatnonzero(errors[1:] < threshold) + 1
            idx = int(hits[0]) if len(hits) else None
            converged = bool(complete and errors[-1] < threshold)
            v, p = None, None
            if idx is not None and fine is not None:
                t, v_test, p_test = traces[idx][:, :-1]
                v = float(np.mean(abs(v_test - np.interp(t, fine[0], fine[1]))))
                p = float(np.mean(abs(p_test - np.interp(t, fine[0], fine[2]))))
            rows.append(dict(case=case, pfc=int(pfc), dt_ms=ms, threshold=threshold,
                             completed_beats=len(errors), last_LA_mmHg=last_la,
                             final_below=int(converged),
                             first_index=idx, first_beat=idx+1 if idx is not None else None,
                             V_mL=v, p_mmHg=p))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("reference.csv"))
    args = parser.parse_args()
    if not 1 <= args.samples <= 1000 or args.workers < 1:
        parser.error("Set 1..1000 samples and a positive worker count")
    if importlib.metadata.version("CircAdapt") != "2409":
        parser.error("Use the 2409 release for this experiment")

    cohort = np.random.RandomState(1).random_sample((1000, 25))
    tasks = [(i, cohort[i], pfc) for i in range(args.samples) for pfc in (False, True)]
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "_stability_functions.py"
        with urllib.request.urlopen(UPSTREAM, timeout=45) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise RuntimeError("Author file checksum mismatch")
        path.write_bytes(data)
        with multiprocessing.Pool(args.workers, initialize, (path,)) as pool, \
                args.output.open("w", newline="", encoding="utf-8") as stream:
            writer, all_rows = None, []
            for n, rows in enumerate(pool.imap(evaluate, tasks), 1):
                if writer is None:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                writer.writerows(rows)
                stream.flush()
                all_rows.extend(rows)
                print(f"{n}/{len(tasks)} tasks", flush=True)

    for pfc in (0, 1):
        for ms in (0.1, 1.0, 2.0, 5.0):
            data = [r for r in all_rows if r["pfc"] == pfc and r["dt_ms"] == ms
                    and r["threshold"] == (1e-2 if pfc else 1e-1)]
            beats = [r["first_index"] for r in data if r["final_below"]]
            errors = [[r["V_mL"], r["p_mmHg"]] for r in data if r["V_mL"] is not None]
            print(f"PFC={pfc} step={ms}ms final_below={len(beats)}/{len(data)}",
                  "median_index", np.median(beats) if beats else "missing",
                  f"comparable={len(errors)}", "median_MAE_mL_mmHg",
                  np.median(errors, axis=0) if errors else "missing")
            if ms == 0.1 and not pfc and not errors:
                raise RuntimeError("No valid unregulated reference cases")


if __name__ == "__main__":
    main()
