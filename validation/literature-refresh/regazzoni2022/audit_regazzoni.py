"""Offline checks using Python stdlib, eon-trace and eon-cardio0d."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from common import ROOT, check, grid, read

DIGEST = {
    "figure": "413516974b10b4563f14aae91d24d834ab0276b9e9797f024024c3c1545750d0",
    "explore": "ae8b9c25a7f633b898300292effa2e380b510fff1a36b2b8e075594ae74ced57",
    "steady": "e2a8e6a623243cab47dee192c81ba5e9a57a6ddd52dfcc9f70e82fef4711ecb6",
    "ks": "709226c12264dd3e272d82126468e9ffb76cf5b4f1989fef84889072e3cfb999",
}


def digest(folder):
    def payload(f):
        return f.name.encode()+b"\0"+f.read_bytes().replace(b"\r\n", b"\n")
    return sha256(b"".join(payload(f) for f in sorted(folder.iterdir())
                           if f.suffix in (".csv", ".json"))).hexdigest()


def close(x, y, tol=1.e-10):
    check(math.isclose(float(x), float(y), rel_tol=tol, abs_tol=tol), (x, y))


def figures(trace):
    for key, expected in DIGEST.items():
        check(digest(ROOT/key) == expected, key+" archive changed")
    _, d = grid()
    check(len(d) == 28, "traces")
    for r in read(ROOT/"figure/coverage.csv"):
        check(int(r["hits"])/int(r["count"]) >= .97, "publisher coverage")
    for r in read(ROOT/"figure/publication.csv"):
        check(abs(float(r["frame_difference_ms"])) < .2, "publisher ticks")
    folder = ROOT/"measurements"
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-B", ROOT/"measure.py", trace, "--out", tmp],
                       check=True, stdout=subprocess.PIPE)
        check(sorted(f.name for f in folder.glob("*.csv")) ==
              sorted(f.name for f in Path(tmp).glob("*.csv")), "measurements")
        for path in folder.glob("*.csv"):
            x, y = read(path), read(Path(tmp)/path.name)
            check(len(x) == len(y), path.name)
            for a, b in zip(x, y):
                check(a.keys() == b.keys(), path.name)
                for k in a:
                    if a[k] != b[k]:
                        close(a[k], b[k])
    check([r["within_limit"] for r in read(folder/"consistency.csv")] == ["0"]*3,
          "retain period and flow discrepancies")
    check([r["within_rounding"] for r in read(folder/"daily.csv")] == ["1"]*4, "daily work")
    check([r["within_limit"] for r in read(folder/"balance.csv")] == ["1"]*5+[""], "balance")


def archive():
    folder = ROOT/"explore"
    p = read(folder/"prediction.csv")
    check(len(p) == 28 and max(float(r["relative_later"]) for r in p) < .0036, "later segment")
    initial = read(folder/"inference.csv")[0]
    check((initial["n_train"], initial["n_later"]) == ("551", "283"), "split")
    check(float(initial["R_SA"]) < .65 and float(initial["R_PA"]) < .04, "conditional R")
    for a in read(folder/"steps.csv"):
        check(float(a["pressure_error_mmHg"]) < 3.e-5 and
              abs(float(a["balance_error_J"])) < 1.e-5, "continuous transient")
    folder = ROOT/"steady"
    for label, bits in (("table_forward", "00000"), ("table_literal", "00000"),
                        ("inferred", "10111")):
        d = [r for r in read(folder/"daily.csv") if r["case"] == label]
        check(len(d) == 6 and d[0]["calibrated"] == "1" and d[0]["within_limit"] == "" and
              "".join(r["within_limit"] for r in d) == bits, label+" graded separately")
        h = [r for r in read(folder/"history.csv") if r["case"] == label]
        check(len(h) == 4 and all((float(r["net_AV_ml"]) < 0) == (label == "table_literal")
                                  and float(r["phase_error"]) < 1.e-8
                                  and abs(float(r["balance_error_J"])) < 1.e-5 for r in h), label)
    wall = read(ROOT/"ks/interfaces.csv")
    check(len(wall) == 16 and len(read(ROOT/"ks/peaks.csv")) == 96, "KS coverage")
    for r in wall:
        close(float(r["raw_J"])-float(r["interface_J"]), r["accounted_J"])
        check((abs(float(r["interface_J"])) < 1.e-11) == (r["sign"] == "opposite"), "KS sign")
        check((r["periodic"] == "1") == (r["limit"] == "120"), "KS window")
        target = {"ks_full": {"production": "0", "opposite": "1"},
                  "diagnostic": {"production": "4", "opposite": "3"}}
        check(r["peaks"] == target[r["case"]][r["sign"]], "KS grading")


def invoke(exe, case, *flags, expected=0):
    with tempfile.TemporaryDirectory() as folder:
        p = subprocess.run([exe, case, "--out", folder, *flags],
                           capture_output=True, text=True)
        check(p.returncode == expected, p.stderr)
        target = Path(folder)/case.stem
        check(p.stdout.strip() == target.with_suffix(".json").read_text().strip(), "stdout")
        return json.loads(p.stdout), target.with_suffix(".csv").read_bytes()


def replay(exe, full):
    case = ROOT/"explore/inferred.json"
    base, raw = invoke(exe, case)
    report, wave = invoke(exe, case, "--energy")
    energy = report.pop("energy")
    check(report == base and wave == raw and "energy" not in base, "opt-in only")
    check(energy["evaluations"] == 33320 and energy["substeps"] == 8330, "RK coverage")
    check(energy["max_stage_error_w"] < 1.e-10 and energy["max_cumulative_error_j"] < 1.e-7,
          "stage and endpoint energy")
    close(energy["active_j"]*86.4/.833, 182.28304446438, 1.e-7)
    close(energy["stored_change_j"], .00988627580665, 1.e-8)
    # Sparse output neither reweights power nor truncates the integration interval.
    with tempfile.TemporaryDirectory() as tmp:
        sparse = Path(tmp)/"tail.json"
        source = json.loads(case.read_text())
        source.update(first_sample=1, sample_every=1000)
        sparse.write_text(json.dumps(source), encoding="utf-8")
        sampled, _ = invoke(exe, sparse, "--energy")
        check(sampled["energy"] == energy and sampled["last_sample_s"] < .833, "unsampled tail")
    repo = ROOT.parents[2]
    be, _ = invoke(exe, repo/"examples/mixed.yaml", "--energy", "--diagnostics", "--pv-work")
    b = be["energy"]
    check(b["be_damping_j"] > 0 and abs(b["accounted_error_j"]) < 1.e-7, "BE damping")
    if not full:
        return
    for row in read(ROOT/"steady/history.csv"):
        if row["steps"] != "8192" or row["mode"] != "calibrated":
            continue
        r, _ = invoke(exe, ROOT/"steady"/(row["case"]+".json"), "--energy", "--pv-work")
        e = r["energy"]
        check(r["converged"] and e["max_cumulative_error_j"] < 1.e-5, row["case"])
        for node in e["nodes"]:
            k = node["node"]
            if k in ("LV", "RV"):
                close(node["active_j"]*86.4/e["duration_s"], row[k+"_kJ_day"], 1.e-6)
    ks, _ = invoke(exe, repo/"examples/ks_full.yaml", "--energy", expected=2)
    check(not ks["converged"] and abs(ks["energy"]["interface_j"]) > .01, "KS production sign")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", required=True, type=Path)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    figures(args.trace.resolve())
    archive()
    replay(args.exe.resolve(), args.full)
    print("Regazzoni 2022: 28 traces and 4 daily works. Period and flow checks remain outside limits.")


if __name__ == "__main__":
    main()
