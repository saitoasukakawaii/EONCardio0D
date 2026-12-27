"""Fixed design for the two-observation study. No model or result imports."""
import csv
from hashlib import sha256
import io
import math
from pathlib import Path
from statistics import NormalDist

HERE = Path(__file__).resolve().parent
COLOR_SHA = "c6a714f6d1585e77930fb2ae46173765dba54f9f0de8030af3db3efa2b5e9312"
TOOLBOX = "4551fff32ff6a9fbd90f781e2baf9c765d58d6f42befe42de39d96396a34e262"
COLOR_LIMIT = .05
TV_LIMIT = .20
BALANCE_LIMIT = 1e-7
PA_LIMIT = .0002
ORDER_LIMIT = 1e-12
PRIOR = ("normal","uniform")
SD = (10,30)
OBS = ("prior","before","30","40","50","60","70")
SHOWN = ("prior","before","30","70")
PANELS = tuple(f"{n}{k}{i}" for n in (5,6) for k in "AB" for i in (1,2,3,4))
GRID = "main"
SOURCES = ("5A","5B","6")
VARIANTS = ("median","q05","q95","center")
ANSWERS = [(v,c) for v in (850,2000,2825,3350,3400,3500,3600,3700,4200,4825,6200,6825,8800)
           for c in (.001,.01,.05,.1,.5,1.,2.,2.95)]
COLUMNS = "initial_ml,c,pa_240,pa_480,steady_before,steady_after,splits,max_depth,max_residual_ml"
COLUMNS3 = ("initial_ml,c,r,pa_240,pa_480,steady_before,steady_after,splits,max_depth,"
            "vascular_splits,max_pair_defect_ml,max_residual_ml")
WIDTH = len(COLUMNS.split(","))
C_BINS = ((0,.15,120),(.15,2.,180),(2.,3.,45))


def require(condition,message):
    if not condition:
        raise ValueError(message)


def crosscheck(file=HERE/"colors.csv",expected=COLOR_SHA):
    raw = file.read_bytes().replace(b"\r\n",b"\n")
    require(sha256(raw).hexdigest()==expected,"Image sampling digest")
    rows = list(csv.reader(io.StringIO(raw.decode("ascii"))))
    require(rows.pop(0)==["panel","row",*(f"col{i}" for i in range(50))],"Color columns")
    require(len(rows)==len(PANELS)*50,"Color grid size")
    result = {k:[] for k in PANELS}
    for offset,r in enumerate(rows):
        key = PANELS[offset//50]
        require(r[:2]==[key,str(offset%50)] and len(r)==52,"Palette order")
        pixels = list(map(int,r[2:]))
        require(min(pixels)>=0 and max(pixels)<64,"Color level")
        result[key].append(pixels)
    return result


def ranges(code,variant):
    # Quantile of the minimum of 10,000 i.i.d. positive samples.
    p = -math.expm1(math.log1p(-{"q05":.05,"q95":.95}.get(variant,.5))/10000)
    if code=="6":
        return 2825.,6825.,2*p,2.
    normal = NormalDist(1,.5)
    low = normal.inv_cdf(normal.cdf(0)+p*(1-normal.cdf(0)))
    if code=="5A":
        return 610.,8585.,low,2.75
    require(code=="5B","Unknown design")
    return 765.,9055.,low,2.61
