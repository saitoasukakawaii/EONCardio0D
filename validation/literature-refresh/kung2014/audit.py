"""Check saved Kung comparison arithmetic and coverage offline, without NumPy."""
import argparse
import json
import math
from pathlib import Path

from spec import (CLOSED_LIMITS, COLUMNS, DRIFT, DT, HALF_LAST, HERE, LIMITS, PULMONARY_LIMITS,
                  PULMONARY_NUMERICAL, REFINEMENT, SHA256, heart_rate, oxygen, oxygen_targets, targets)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def near(a, b):
    require(math.isfinite(a) and abs(a-b)<1e-10, (a,b))


def read(folder, filename):
    report = json.loads((folder/filename).read_text(encoding="utf8"))
    require(report["sha256"] == SHA256, filename)
    rows = {(r["body"],r["met"]):r for r in report["rows"]}
    require(len(rows) == len(report["rows"]) == 12 and rows.keys()==targets().keys(), filename)
    return report, rows


def statistics(row):
    a,b,c = (row[k] for k in ("bias","rmse","max_abs"))
    require(abs(a) <= b+1e-12 and 0 <= b <= c+1e-12 and math.isfinite(c), "Residuals")
    require(0 < row["span"] and 0 < row["target_span"], "Waveform spans")
    require(abs(row["target_span"]-row["span"]) <= 2*c+1e-10, "Range inequality")


def check(root):
    paper, o2 = targets(), oxygen_targets()
    obs, author = read(root, "observations.json")
    lung, driven = read(root, "pulmonary.json")
    full, closed = read(root, "closed.json")
    require(obs["limits"]==LIMITS and lung["limits"]==PULMONARY_LIMITS and
            lung["numerical_limit"]==PULMONARY_NUMERICAL and full["limits"]==CLOSED_LIMITS and
            full["refinement"]==REFINEMENT and full["drift_limit_ml"]==DRIFT, "Unexpected criteria")
    require(full["duration_s"]==12 and full["dt_us"]==[20,10], "Protocol")
    require(sum(r["samples"] for r in author.values()) == obs["samples"] == 27772, "Sampling")
    for key, target in paper.items():
        a,l,c = author[key], driven[key], closed[key]
        n = a["samples"]
        near(a["hr_eq2_bpm"],heart_rate(*key))
        near(a["measures"]["hr_bpm"],240/(n*DT))
        near(a["duration_error_ms"],n-240000/heart_rate(*key))
        require(a["duration_pass"] and abs(a["duration_error_ms"])<=2, "Recording duration")
        for k,x in target.items():
            diff = a["measures"][k]-x
            near(a["signed_errors"][k],diff)
            require(a["rounding"][k] == (abs(diff)<=HALF_LAST[k]), "Printed precision")
            if k in LIMITS:
                require(a["screen"][k] and abs(diff)<=LIMITS[k], "Author/print screening")
        near(a["o2_l_per_l"],oxygen(*key,a["measures"]["co_l_min"]))
        near(a["o2_error"],a["o2_l_per_l"]-o2[key])
        require(l["samples"]==n and 2<=l["cycles"]<=4 and 0<=l["peak_sample"]<n, "Replay window")
        require(set(l["numerical"])=={"pressure_mmhg","volume_ml","initial_ml","inlet_mean_mmhg","drift_ml"},
                "Incomplete matrix comparison")
        require(l["valid"] and all(0 <= x < PULMONARY_NUMERICAL for x in l["numerical"].values()),
                "Matrix exponential")
        e = l["pressure_mmhg"]
        statistics(e)
        require(l["passed"] and e["rmse"]<=PULMONARY_LIMITS["rmse_mmhg"] and
                e["max_abs"]<=PULMONARY_LIMITS["max_mmhg"], "Pulmonary screening")
        p,f = c["primary"],c["fine"]
        require(0<=c["scaling_error"]<1e-10, "DC scaling")
        for data,dt in ((p,20),(f,10),(c["clock5"]["metrics"],20)):
            hr = heart_rate(*key)
            if data is c["clock5"]["metrics"]:
                hr = float(format(hr, ".5g"))
            near(data["hr_bpm"],hr)
            require(data["samples"] == math.ceil(240/hr*1e6/dt), "Four beats")
            require(0<=data["drift_ml"]<DRIFT, "Closed-loop drift")
            for k in ("bsa","body_scale","sys_scale","pvr_scale","leg_scale"):
                near(l["scaling"][k],data[k])
        for data in (a,p,f,c["clock5"]["metrics"]):
            negative = key==("B",6)
            require((data["min_e_mmhg_ml"]<0) == negative and
                    (data["negative_samples"]>0) == negative and
                    0<=data["negative_samples"]<=data["samples"], "Signed wall interval")
        for k,x in target.items():
            near(c["signed_errors"][k],p[k]-x)
            near(c["step_difference"][k],p[k]-f[k])
        require(c["passed"]==sum(abs(p[k]-target[k])<=limit for k,limit in CLOSED_LIMITS.items()),
                "Table 3 screening")
        require(c["rounded"]==sum(abs(p[k]-target[k])<=limit for k,limit in HALF_LAST.items()),
                "Rounding")
        require(c["refined"] and all(abs(p[k]-f[k])<lim for k,lim in REFINEMENT.items()), "Refinement")
        near(c["o2_table"],o2[key])
        near(c["o2_l_per_l"],oxygen(*key,p["co_l_min"]))
        for series in (c["wave"],c["clock5"]["wave"]):
            require(set(series)==set(COLUMNS), "Incomplete waveform coverage")
            for k,stats in series.items():
                statistics(stats)
                require(0<=stats["peak_sample"]<n, "Invalid peak index")
                near(stats["target_span"],c["wave"][k]["target_span"])
        near(e["target_span"],c["wave"]["ppul"]["target_span"])
    for k in HALF_LAST:
        require(obs["rounded"][k]==sum(r["rounding"][k] for r in author.values()), "Author rounding")
    require(obs["matched_durations"]==12 and obs["screened"]==dict.fromkeys(LIMITS,12), "Author totals")
    require(lung["valid"]==lung["passed"]==full["refined"]==12,"Coverage")
    require(full["passed"]==sum(r["passed"] for r in closed.values())==108, "Screening total")
    require(full["rounded"]==sum(r["rounded"] for r in closed.values()), "Printed total")
    print("Kung 2014: 27772 author samples, 12 pulmonary, 12 paired closed-loop and 12 clock comparisons")
    print("Table 3: %d/108 screened, %d/108 within half the last digit"%(full["passed"],full["rounded"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=HERE/"evidence")
    check(parser.parse_args().directory)
