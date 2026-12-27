"""Make a self-contained comparison of mean flow, paper readings and equilibrium.

Checks all 279 predictions against the saved evidence before drawing fresh curves.
"""
import argparse
import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from audit import check
from spec import CHANNELS, CONSTANTS, FIG_LIMITS, HERE, NAMES, SERIES, require
from verify import figures, run


def columns(data,names,indices):
    return {k:np.round(data[k][indices],8).tolist() for k in names}


def build(exe,folder):
    check(folder)
    with (folder/"comparison.csv").open(encoding="utf8") as f:
        saved = list(csv.DictReader(f))
    states = json.loads((folder/"results.json").read_text(encoding="utf8"))["runs"]
    data = dict(points=[],limits=FIG_LIMITS,series=SERIES,models={})
    for p in saved:
        data["points"].append([p["figure"],p["series"],float(p["input"]),float(p["reading"]),
                               float(p["text_s1"]),float(p["table"])])
    with TemporaryDirectory() as tmp:
        for preset,constants in CONSTANTS.items():
            curves = run(exe,Path(tmp),preset,"starling",40)
            fluid = run(exe,Path(tmp),preset,"fluid",40)
            rows = figures(curves,fluid,constants)
            require(len(rows)==len(saved) and all(abs(r[4]-float(p[preset]))<1e-7
                    for r,p in zip(rows,saved)), "New curves disagree with the archived screening")
            for record in states[preset]["landmarks"]:
                i = round(record["time_s"]*10)
                require(all(abs(fluid[k][i]-record[k])<1e-7 for k in NAMES),"Changed landmark")
            # Preserve the transient and fine timing around the intervention ends.
            take = np.unique(np.r_[0:451,0:36001:10,15900:16801,29900:30101])
            levels = {}
            with (folder/f"{preset}-equilibrium.csv").open(encoding="utf8") as f:
                equilibrium = list(csv.DictReader(f))
            for i,name in enumerate(SERIES):
                group = curves["logc"]==float(name.split("=")[1])
                branch = columns(curves,("Pv_mmHg","SV_ml"),group)
                for setting,offset in (("fixed",0),("closed",306)):
                    start = offset+i*51
                    block = equilibrium[start:start+51]
                    branch[setting] = {k:[round(float(row[k]),8) for row in block]
                                       for k in ("initial_ml",*CHANNELS,"SV_ml")}
                levels[name] = branch
            p0,k,v0 = constants
            data["models"][preset] = dict(
                fluid=columns(fluid,("time_s",*CHANNELS),take),
                start=columns(fluid,("time_s","SV_ml","predicted_SV_ml"),slice(451)),
                levels=levels,
                pressure=[round(p0*math.expm1(k*(i/10-v0)),8) for i in range(501)])
    return data


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--evidence",type=Path,default=HERE/"evidence")
    args = parser.parse_args()
    payload = json.dumps(build(args.exe.resolve(),args.evidence),separators=(",",":"),
                         allow_nan=False).replace("<",r"\u003c")
    template = (HERE/"report.html").read_text(encoding="utf8")
    require(template.count("__REVIEW_DATA__")==1,"Missing data placeholder")
    with args.output.open("x",encoding="utf8") as f:
        f.write(template.replace("__REVIEW_DATA__",payload))
    print(args.output,args.output.stat().st_size)
