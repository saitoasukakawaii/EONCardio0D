"""Kung 2014 sources, printed precision and comparison limits. No solver dependencies."""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
URL = "https://cecas.clemson.edu/ekung/files/fontan_exercise.zip"
SHA256 = "1e7b1a3e973cc0d8adf70ef86bcb7b664c567a098f4371ec687291d431e4bca3"
BODY = {"A":("small_patient", 50, 150), "B":("large_patient", 75, 180)}
COLUMNS = "pao psa psv ppul pith vsa vsv qav qao qivc qsvc".split()
DT = .001
LIMITS = dict(hr_bpm=1., co_l_min=.05, pao_mmhg=.2, psa_mmhg=.2, ppul_mmhg=.2, svc_l_min=.05, ivc_l_min=.05)
HALF_LAST = dict(hr_bpm=.5, co_l_min=.005, pao_mmhg=.05, psa_mmhg=.05,
                 ppul_mmhg=.05, svc_l_min=.005, ivc_l_min=.005, sv_ml=.05, ef=.0005)


def targets():
    with (HERE/"table3.csv").open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    result = {(row["body"],int(row["met"])):{key:float(row[key]) for key in HALF_LAST} for row in rows}
    if len(rows) != 12 or set(result) != {(name, m) for name in BODY for m in range(1,7)}:
        raise ValueError("Incomplete Table 3")
    return result


def oxygen_targets():
    with (HERE/"table3.csv").open(encoding="utf8", newline="") as f:
        return {(r["body"], int(r["met"])):float(r["o2_l_per_l"]) for r in csv.DictReader(f)}


def oxygen(name, met, co):
    return .0035*BODY[name][1]*met/co


def heart_rate(name, met):
    return 212.4*met**.3016/BODY[name][1]**.25


CLOSED_LIMITS = dict(LIMITS, sv_ml=.5, ef=.005)
REFINEMENT = {key:.01 for key in LIMITS if key != "hr_bpm"}
DRIFT = 1e-6
PULMONARY_LIMITS = {"rmse_mmhg": .2, "max_mmhg": .5}
PULMONARY_NUMERICAL = 1e-7
