"""Audit the author's 11-channel simulated waveforms against Kung et al. (2014)."""
import argparse
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from spec import (BODY, COLUMNS, DT, HALF_LAST, LIMITS, SHA256, URL, heart_rate,
                  oxygen, oxygen_targets, targets)


def archive(path):
    if path.stat().st_size != 675983:
        raise ValueError("Expected Clemson waveform package, not the Mendeley model source")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unrecognized archive, review version before use")
    waves = {}
    with ZipFile(BytesIO(raw)) as z:
        for (name, m) in targets():
            member = f"fontan_exercise/{BODY[name][0]}/MET{m}.csv"
            data = np.loadtxt(BytesIO(z.read(member)), delimiter=",")
            if data.ndim != 2 or data.shape[1] != len(COLUMNS) or not np.isfinite(data).all():
                raise ValueError(member)
            waves[name,m] = dict(zip(COLUMNS, data.T))
    return waves


def compare(y, ref):
    e = y-ref
    return dict(bias=float(e.mean()), rmse=float(np.sqrt(np.mean(e*e))),
                max_abs=float(np.max(np.abs(e))), span=float(np.ptp(y)), target_span=float(np.ptp(ref)))


def measures(d):
    # Four equal-duration bins over the recorded breathing cycle. No
    # assumption that the first row is precisely a valve opening event.
    q = d["qao"]
    v = d["vsv"]
    n = len(v)
    segments = [v[round(k*n/4):round((k+1)*n/4)] for k in range(4)]
    return dict(hr_bpm=240/(n*DT), co_l_min=float(q.mean()*.06),
                sv_ml=float(np.mean([np.ptp(x) for x in segments])),
                ef=float(np.mean([np.ptp(x)/x.max() for x in segments])),
                pao_mmhg=float(d["pao"].mean()), psa_mmhg=float(d["psa"].mean()),
                ppul_mmhg=float(d["ppul"].mean()), svc_l_min=float(d["qsvc"].mean()*.06),
                ivc_l_min=float(d["qivc"].mean()*.06))


def check(name, met, d, expected):
    values = measures(d)
    duration = len(d["vsv"])*DT
    theory = heart_rate(name, met)
    residual = duration-240/theory
    offsets = {key:values[key]-target for key, target in expected.items()}
    diff = d["qav"]-d["qao"]
    increments = np.diff(d["vsv"])-.5*DT*(diff[1:]+diff[:-1])
    # Compare in pressure units. The orifice law applies only on the positive branch.
    gap = np.maximum(0., d["psv"]-d["pao"])-1.15e-5*d["qao"]**2
    qpul = d["qivc"]+d["qsvc"]
    n = len(diff)
    edv = np.mean([d["vsv"][round(k*n/4):round((k+1)*n/4)].max() for k in range(4)])
    _, kg, cm = BODY[name]
    v0 = 67*math.sqrt(kg*cm/3600)-100
    inferred = (d["psv"]-d["pith"])/(d["vsv"]-v0)
    oxygen_estimate = oxygen(name, met, values["co_l_min"])
    return dict(body=name, met=met, samples=len(diff), duration_error_ms=residual*1e3,
                duration_pass=abs(residual) <= .002, hr_eq2_bpm=theory, measures=values,
                ef_ratio_of_means=float(values["sv_ml"]/edv), min_e_mmhg_ml=float(inferred.min()),
                negative_samples=int((inferred<0).sum()), o2_l_per_l=oxygen_estimate,
                o2_error=oxygen_estimate-oxygen_targets()[name,met],
                sv_from_flow_ml=float(DT*d["qao"].sum()/4), window_span_ml=float(np.ptp(d["vsv"])),
                pulmonary_effective_r=float((d["ppul"]-d["psa"]).mean()/qpul.mean()),
                delta_caval_minus_aorta_l_min=float((qpul-d["qao"]).mean()*.06),
                ventricular_step_ml=float(abs(increments).max()),
                ventricular_cumulative_ml=float(abs(np.cumsum(increments)).max()),
                aortic_min_flow_ml_s=float(d["qao"].min()), aortic_pressure_error_mmhg=float(abs(gap).max()),
                signed_errors=offsets, rounding={k:abs(v) <= HALF_LAST[k] for k,v in offsets.items()},
                screen={k:abs(offsets[k]) <= limit for k,limit in LIMITS.items()})


def audit(path):
    waves = archive(path)
    rows = [check(n,m,waves[n,m],target) for (n,m),target in targets().items()]
    screened = {key:sum(row["screen"][key] for row in rows) for key in LIMITS}
    rounded = {key:sum(row["rounding"][key] for row in rows) for key in HALF_LAST}
    duration = sum(row["duration_pass"] for row in rows)
    return dict(source=URL, sha256=SHA256, paper="https://doi.org/10.1115/1.4027271",
                scope="Author simulations vs. Table 3 only", samples=sum(r["samples"] for r in rows),
                limits=LIMITS, screened=screened, rounded=rounded, matched_durations=duration, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.archive)
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out/"observations.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(report["samples"], "samples, durations:", report["matched_durations"])
    print("Within printed precision:", report["rounded"])
    print("Engineering screen:", report["screened"])
    if report["matched_durations"] != 12 or min(report["screened"].values()) < 12:
        raise SystemExit(2)
