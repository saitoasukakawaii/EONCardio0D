"""Generate a local, self-contained comparison from verified EON runs and the author's ZIP.

The generated file includes reference samples for local viewing. Do not commit it.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from observations import archive, compare
from source_audit import check as audit_source
from source_spec import METRICS
from spec import COLUMNS, HALF_LAST, HERE, SHA256, CLOSED_LIMITS, targets, oxygen_targets


def add_generic(report, folder):
    result = audit_source(folder/"source.json")
    if not result["public_sha256"]:
        raise ValueError("Include --waveforms when running source_replay.py")
    report["generic"] = {}
    for mode, total in result["totals"].items():
        if "public_passed" not in total:
            continue
        report["generic"][mode] = total
        for key, item in report["cases"].items():
            run = result["cases"][key]["modes"][mode]
            with (folder/mode/(key+".csv")).open(encoding="utf8") as stream:
                if stream.readline().strip().split(",") != COLUMNS:
                    raise ValueError("Unexpected public channel order")
                y = np.loadtxt(stream, delimiter=",")
            if y.shape != (run["wave"]["rows"],len(COLUMNS)) or not np.isfinite(y).all():
                raise ValueError(f"Incomplete trace for {key} {mode}")
            item[mode] = {}
            check = dict(zip(METRICS,run["table"]["values"]))
            check["errors"] = {}
            item.setdefault("generic",{})[mode] = check
            for i,k in enumerate(COLUMNS):
                ref = np.array(item["reference"][k])
                stats = compare(y[:,i],ref)
                if not all(np.isclose(stats[m],run["wave"][m][i],rtol=1e-10,atol=1e-12)
                           for m in ("bias","rmse","max_abs")):
                    raise ValueError(f"Stale waveform for {key} {mode} {k}")
                mismatch = [j for j,v in enumerate(y[:,i]) if float(format(v,".5g"))!=ref[j]]
                if len(ref)-len(mismatch)!=run["wave"]["exact"][i]:
                    raise ValueError(f"Rounding mismatch for {key} {mode} {k}")
                check["errors"][k] = dict(count=len(mismatch),
                                          first=mismatch[0] if mismatch else None,
                                          limit=run["wave"]["limits"][i])
                item[mode][k] = np.round(y[:,i],11).tolist()


def build(results, original, source=None):
    evidence = json.loads((results/"closed.json").read_text(encoding="utf8"))
    if evidence.get("sha256") != SHA256 or evidence.get("limits") != CLOSED_LIMITS:
        raise ValueError("Run verify.py with the matching --archive first")
    paper = targets()
    waves = archive(original)
    rows = {(r["body"],r["met"]):r for r in evidence["rows"]}
    if rows.keys()!=paper.keys() or len(evidence["rows"])!=12:
        raise ValueError("Expected twelve complete cases")
    cases = {}
    for key, ref in waves.items():
        row = rows[key]
        name = f"{key[0]}{key[1]}"
        item = dict(reference={k:v.tolist() for k,v in ref.items()},
                    target=dict(paper[key],o2_l_per_l=oxygen_targets()[key]),
                    primary=row["primary"], sensitivity=row["clock5"]["metrics"])
        for mode, label, stats in [("20","main",row["wave"]), ("clock5","clock",row["clock5"]["wave"])]:
            path = results/"runs"/f"{name}-{mode}.csv"
            data = np.loadtxt(path, skiprows=1, delimiter=",")[-len(ref["pao"]):]
            traces = {}
            for k,y in zip(COLUMNS,data[:,1:].T):
                metrics = compare(y,ref[k])
                if not all(np.isclose(stats[k][metric],v,rtol=1e-10,atol=1e-12) for metric,v in metrics.items()):
                    raise ValueError(f"Waveform is inconsistent with {name} {mode} {k}")
                traces[k] = np.round(y,9).tolist()
            if set(traces)!=set(COLUMNS):
                raise ValueError(f"Incomplete CSV {path}")
            item[label] = traces
        cases[name] = item
    report = dict(cases=cases, limits=CLOSED_LIMITS, precision=dict(HALF_LAST,o2_l_per_l=.0005),
                  passed=evidence["passed"], printed=evidence["rounded"], refined=evidence["refined"])
    if source:
        add_generic(report, source)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True, help="verify.py output containing runs/")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source", type=Path, help="Optional source_replay.py output with --waveforms")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    payload = json.dumps(build(args.results,args.archive,args.source), separators=(",",":"), allow_nan=False)
    template = (HERE/"report.html").read_text(encoding="utf8")
    if template.count("{{DATA}}") != 1:
        raise ValueError("Missing data slot")
    with args.out.open("x", encoding="utf8") as output:
        output.write(template.replace("{{DATA}}",payload.replace("<",r"\u003c")))
    print(args.out)
