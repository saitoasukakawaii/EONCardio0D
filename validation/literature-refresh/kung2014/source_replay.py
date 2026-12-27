"""Run a generic EON CLI on the original exercise inputs, with optional references.

Run with --a and --b for waveform comparisons to the archived author program.
--waveforms adds the public Clemson examples and two text-precision variants.
No archive member is executed. A temporary directory keeps large CSVs local.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
import yaml

import observations
import source_inputs as si
from source_parameters import generate, check_archived
from source_spec import (COLUMNS, DRIFT, HISTORY, INPUT, INPUT_SHA, METRICS, PRINT,
                         PUBLIC_COLUMNS, PUBLIC_IDS, REL, score_sheet, table)
from spec import BODY, HERE, SHA256

# Reuse the earlier literal PlotResults.m interpretation unchanged.
sys.path.insert(0, str(HISTORY))
import score_table3 as historical


def text_inputs(paths):
    inputs = json.loads(si.checked(INPUT.read_bytes().replace(b"\r\n", b"\n"), INPUT_SHA))
    if paths and inputs != si.extract(paths):
        raise ValueError("Archived and saved input sets disagree")
    check_archived(inputs)
    sample = yaml.safe_load((HERE/"source_A1.yaml").read_text(encoding="utf8"))
    if sample != si.config(inputs, "A1", stage_only=True):
        raise ValueError("Inconsistent standalone example")
    for key, target in table().items():
        if [int(key[1]),*target] != historical.TABLE["patients"][key[0]]["rows"][int(key[1])-1]:
            raise ValueError("Historical and current transcriptions disagree")
    return inputs


def reference(paths):
    result = {}
    for body, path in paths.items():
        with si.read_history(path, body) as z:
            for old in si.receipt(body)["reports"]:
                k = body + str(old["MET"])
                base = f"MET{k[1]}/"
                ref = np.loadtxt(BytesIO(z.read(base+"AllData")))
                prev = np.loadtxt(BytesIO(z.read(base+"independent.csv")), delimiter=",")
                if (ref.shape != (12000,33) or prev.shape != (12000,34)
                        or not np.isfinite(ref).all() or not np.isfinite(prev).all()):
                    raise ValueError(f"{k} invalid archived data")
                error = abs(prev[:,:33]-ref).max(axis=0)
                limit = np.maximum(.001, .00012*np.max(abs(ref),axis=0))
                np.testing.assert_allclose(error, old["waveform_max_abs_errors"], atol=1e-12, rtol=0)
                np.testing.assert_array_equal(limit, old["waveform_limits"])
                if not old["numerical_pass"] or not np.all(error <= limit):
                    raise ValueError(f"{k} historical receipt mismatch")
                result[k] = (ref, prev[:,:33], limit)
    return result


def read_output(folder, key, p):
    path = folder / f"{key}.csv"
    with path.open(encoding="utf8") as stream:
        cols = stream.readline().strip().split(",")
        values = np.loadtxt(stream, delimiter=",")
    if (values.shape != (12000, len(cols)) or len(cols) != len(set(cols))
            or not np.isfinite(values).all()):
        raise ValueError(f"{key} invalid output")
    d = dict(zip(cols, values.T))
    np.testing.assert_allclose(d["time_s"], si.DT * np.arange(49, si.STEPS, 50),
                               rtol=0, atol=2e-12)
    d["Q_pul"] = d["Q_pa1"] + d["Q_pa2"]
    d["P_ith"] = d["P_svc"] - d["V_svc"] / p["Csvc"]
    d["E_sv"] = (d["P_sv"] - d["P_ith"]) / (d["V_sv"] - p["Vsv0"])
    y = np.column_stack([d[k] for k in COLUMNS])
    if not np.isfinite(y).all() or any(min(d[k]) < 0 for k in ("Q_av","Q_ao","Q_legv")):
        raise ValueError(f"{key} invalid derived output or valve flow")
    return y


def public_columns(y):
    # Author channel order in the Clemson release.
    return y[:, PUBLIC_IDS]


def public_error(y, ref):
    tail = public_columns(y)[-len(ref):]
    diff = tail-ref
    peak = abs(diff).max(axis=0)
    limit = np.maximum(.001, .00012*np.max(abs(ref),axis=0))
    rounded = np.array([float(format(v,".5g")) for v in tail.ravel()]).reshape(tail.shape)
    return dict(rows=len(ref), rmse=np.sqrt((diff**2).mean(axis=0)).tolist(),
                bias=diff.mean(axis=0).tolist(), max_abs=peak.tolist(), limits=limit.tolist(),
                exact=(rounded==ref).sum(axis=0).tolist(), passed=int(sum(peak<=limit)))


def scores(y, key, hr, target):
    values, mean_ef = historical.summarize(y, hr, int(key[1]), BODY[key[0]][1])
    row = score_sheet([values[k] for k in historical.KEYS], target)
    row["mean_ef"] = mean_ef
    return row


def evaluate_archive(y, reference_data):
    ref, prev, limit = reference_data
    delta = abs(y-ref)
    errors = delta.max(axis=0)
    older = np.max(abs(y-prev), axis=0)
    return dict(max_abs=errors.tolist(), peak_rows=(delta.argmax(axis=0)+1).tolist(),
                vs_dedicated=older.tolist(), passed=int(sum(errors<=limit)))


def run_model(exe, folder, file, key, p):
    process = subprocess.run([exe, file, "--out", folder], capture_output=True, text=True, timeout=300)
    if process.returncode:
        raise RuntimeError(f"{key} {file}: {process.stderr}")
    result = json.loads(process.stdout)
    if (result["mode"] != "time_course" or result["integrator"] != "rk4"
            or result["total_steps"] != si.STEPS or result["dt_s"] != si.DT
            or result["sample_every"] != 50 or result["first_sample"] != 49
            or result["samples"] != 12000 or result["boundary_net_ml"] != 0):
        raise ValueError(f"{key} unexpected time grid or external contribution")
    y = read_output(folder, key, p)
    if y[-1,-1] != result["last_sample_s"]:
        raise ValueError(f"{key} inconsistent final timestamp")
    return y, result


def one_case(args, key, inputs, modes, saved, wave):
    target = table()[key]
    full = inputs["cases"][key]
    hr = full["parameters"]["fc"]
    row = dict(target=target, modes={})
    if saved is not None:
        row["limits"] = saved[2].tolist()
        row["author_program"] = scores(saved[0], key, hr, target)
    if wave is not None:
        ref = np.column_stack([wave[k] for k in PUBLIC_COLUMNS])
        # The public CSV is a final four-beat window. The original scoring
        # code reads only the mapped columns. HR is an input, not inferred.
        raw = np.full((len(ref),33), np.nan)
        raw[:,PUBLIC_IDS] = ref
        if len(ref) != 1+int(np.floor(240000/hr+.5)):
            raise ValueError(f"{key} different public window")
        row["public"] = scores(raw, key, hr, target)
    for mode in modes:
        case = full if mode in ("projected","full") else generate(inputs, key, "csv5" if mode=="pi" else mode)
        p = case["parameters"]
        config = si.config(inputs, key, case=case, stage_only=mode!="projected")
        file = args.out/mode/(key+".yaml")
        file.write_text(si.model_yaml(config), encoding="utf8")
        if args.models_only:
            continue
        exe = args.pi_exe if mode=="pi" else args.exe
        with TemporaryDirectory(dir=file.parent) as tmp:
            folder = file.parent/"runs"/key if args.keep_csv else Path(tmp)
            y, result = run_model(exe, folder, file, key, p)
        record = dict(table=scores(y, key, p["fc"], target), initial_ml=result["volume_initial_ml"],
                      drift_ml=result["volume_max_residual_ml"], last_s=float(y[-1,-1]),
                      negative_samples=int(sum(y[:,31]<0)))
        if mode in ("projected","full") and saved is not None:
            record["archive"] = evaluate_archive(y, saved)
        if wave is not None and mode != "projected":
            record["wave"] = public_error(y, ref)
            # EON only. The local reference is needed to regenerate the viewer.
            np.savetxt(file.with_suffix(".csv"), public_columns(y)[-len(ref):],
                       delimiter=",", fmt="%.17g", header=",".join(PUBLIC_COLUMNS), comments="")
        row["modes"][mode] = record
    return row


def totals(cases, mode):
    rows = [r["modes"][mode] for r in cases.values()]
    result = dict(table_5pct=sum(r["table"]["relative"] for r in rows),
                  table_printed=sum(r["table"]["printed"] for r in rows),
                  max_drift_ml=max(r["drift_ml"] for r in rows))
    if "archive" in rows[0]:
        result.update(archive_passed=sum(r["archive"]["passed"] for r in rows),
                      archive_failed={key:[col for col,e,l in zip(COLUMNS,
                        row["modes"][mode]["archive"]["max_abs"],row["limits"]) if e>l]
                        for key,row in cases.items() if row["modes"][mode]["archive"]["passed"]<33})
    if "wave" in rows[0]:
        result.update(public_passed=sum(r["wave"]["passed"] for r in rows),
                      rounded_match=sum(sum(r["wave"]["exact"]) for r in rows),
                      public_count=sum(r["wave"]["rows"] for r in rows)*len(PUBLIC_COLUMNS))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--pi-exe", type=Path, help="Optional separate build using the source pi literal")
    parser.add_argument("--models-only", action="store_true")
    parser.add_argument("--a", type=Path)
    parser.add_argument("--b", type=Path)
    parser.add_argument("--waveforms", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--keep-csv", action="store_true", help="Keep full raw solver CSVs and summaries")
    args = parser.parse_args()
    if (bool(args.a)!=bool(args.b) or not 1<=args.jobs<=12 or (args.pi_exe and not args.waveforms)
            or args.models_only==bool(args.exe) or (args.models_only and args.pi_exe)):
        parser.error("Choose --exe or --models-only, --a and --b together, 1..12 jobs, --pi-exe with --waveforms")
    if args.exe:
        args.exe = args.exe.resolve(strict=True)
    if args.pi_exe:
        args.pi_exe = args.pi_exe.resolve(strict=True)
    paths = {"A":args.a, "B":args.b} if args.a else {}
    inputs = text_inputs(paths)
    saved = reference(paths)
    waves = observations.archive(args.waveforms) if args.waveforms else {}
    modes = ["projected","full"]
    if waves or args.models_only:
        modes += ["hr5","csv5"]
    if args.pi_exe:
        modes += ["pi"]
    args.out.mkdir(parents=True, exist_ok=False)
    for mode in modes:
        (args.out/mode).mkdir()

    def run(key):
        return one_case(args, key, inputs, modes, saved.get(key), waves.get((key[0],int(key[1]))))

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        cases = dict(zip(si.CASES, pool.map(run, si.CASES)))
    if args.models_only:
        print(len(modes)*len(cases), "YAML inputs in", args.out)
        return
    summary = {m:totals(cases,m) for m in modes}
    report = dict(input_sha256=INPUT_SHA, author_sha256=si.SOURCE, public_sha256=SHA256 if waves else None,
                  archived=bool(saved), dt_s=si.DT, steps=si.STEPS, first=49, stride=50,
                  columns=COLUMNS, public_columns=PUBLIC_COLUMNS, metrics=METRICS, print_half=PRINT,
                  relative_limit=REL, drift_limit_ml=DRIFT, totals=summary, cases=cases)
    (args.out/"source.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(summary, allow_nan=False, indent=2))
    # Keep the unmodified projection comparison. Only the compatible path
    # is expected to reproduce the archived program at this resolution.
    if (any(t["max_drift_ml"] > DRIFT for t in summary.values())
            or (saved and summary["full"]["archive_passed"] != 396)
            or (waves and summary["csv5"]["public_passed"] != 132)):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
