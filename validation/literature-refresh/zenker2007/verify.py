"""Recompute the deterministic Zenker cross-checks with a native executable and Text S1."""
import argparse
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import subprocess
import tarfile

import numpy as np
from scipy.io import loadmat
from scipy.optimize import least_squares

import reference as reference
from spec import (BREAKS, CONSTANTS, FIG_LIMITS, FIT_TOL, GRID, LEDGER, NAMES, PDF_SHA,
                  POINT_SHA, RESIDUAL, SOURCE_SHA, STEADY, TOLERANCE, readings, require)


def fit(path):
    require(path.stat().st_size==22428, "Unexpected size for Text S1")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest()==SOURCE_SHA, "Text S1 digest")
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as tar:
        def member(name):
            item = tar.getmember("zenker_quantdiag_code/"+name)
            require(item.isfile() and item.size<=1024, name)
            return io.BytesIO(tar.extractfile(item).read())
        names = ("P0lv","kelv","V0lv")
        mat = loadmat(member("opt_p0lv_kelv_v0lv_glower_control.mat"),variable_names=names)
        source = np.array([mat[k].item() for k in names])
        data = np.loadtxt(member("glower_1985_pg11_pv_global_normal.csv"),delimiter=",")
    require(np.array_equal(source,CONSTANTS["text_s1"]), "Calibration mismatch")
    require(data.shape==(18,2) and np.isfinite(data).all(),"Missing calibration points")
    volumes,pressures = data.T

    def law(v,parameters):
        p0,k,v0 = parameters
        return p0*np.expm1(k*(v-v0))

    fitted = least_squares(lambda x:law(volumes,x)-pressures,
                           [38*math.exp(.014*15.3),.014,15.3],method="lm",
                           ftol=1e-13,xtol=1e-13,gtol=1e-13,max_nfev=1000)
    require(fitted.success, fitted.message)
    v = np.linspace(0.,50.,501)
    return dict(points=len(volumes),source=source.tolist(),fitted=fitted.x.tolist(),
                sse_mmHg2=2*fitted.cost,relative=float(np.max(abs(fitted.x/source-1))),
                pressure_mmHg=float(np.max(abs(law(v,fitted.x)-law(v,source)))))


def run(exe,folder,preset,mode,n=None):
    path = folder/f"{preset}-{mode}-{n or 0}.csv"
    args = [exe,mode,preset]+([str(n)] if n is not None else [])
    with path.open("xb") as out:
        subprocess.run(args,stdout=out,check=True)
    with path.open(encoding="ascii") as f:
        names = f.readline().strip().split(",")
        matrix = np.loadtxt(f,delimiter=",")
    expected = set(NAMES)|{"initial_ml","time_s","logc","external_ml","refill_ml","max_residual_ml"}
    if mode=="equilibrium":
        expected.update(("feedback","max_rate"))
    require(len(names)==len(expected) and set(names)==expected and matrix.shape[1]==len(names)
            and np.isfinite(matrix).all(),path)
    x = dict(zip(names,matrix.T))
    t = x["time_s"]
    if mode=="fluid":
        require(np.array_equal(t,np.arange(36001)/10) and np.all(x["initial_ml"]==4825)
                and np.all(x["logc"]==0), "Withdrawal sampling")
        delta = np.clip(t-2000,0,1000)-np.clip(t-600,0,1000)
    elif mode=="starling":
        require(list(zip(x["initial_ml"],x["logc"]))==GRID and np.all(t==600)
                and np.all(x["S"]==.5), "Fixed-drive grid")
        delta = 0.
    else:
        require(list(zip(x["initial_ml"],x["logc"],x["feedback"]))==STEADY
                and np.all(t==0) and np.all(x["S"][:306]==.5)
                and np.all((x["max_rate"]>=0)&(x["max_rate"]<=RESIDUAL)), "Steady grid")
        delta = 0.
    residual = np.maximum.reduce([abs(x["Va_ml"]+x["Vv_ml"]-x["initial_ml"]-delta),
                                 abs(x["external_ml"]-delta),abs(x["refill_ml"])])
    require(np.all((x["max_residual_ml"]>=0)&(x["max_residual_ml"]<=LEDGER))
            and np.all(residual<=x["max_residual_ml"]+1e-11), "Volume ledger")
    if mode=="fluid":
        require(np.all(np.diff(x["max_residual_ml"])>=0), "Noncumulative ledger")
    return x


def matrix(data,rows=slice(None)):
    return np.column_stack([data[k][rows] for k in NAMES])


def compare(a,b):
    require(a.shape==b.shape and a.shape[1]==len(NAMES), "Missing comparison")
    error = abs(a-b)
    return dict(samples=len(error),max_abs=dict(zip(NAMES,error.max(axis=0).tolist())),
                peak_row=dict(zip(NAMES,error.argmax(axis=0).tolist())))


def figures(starling,fluid,constants):
    p0,k,v0 = constants
    out = []
    for row in readings():
        fig,name = row["figure"],row["series"]
        x,y = float(row["input"]),float(row["reading"])
        if fig=="3":
            group = starling["logc"]==float(name.split("=")[1])
            pv = starling["Pv_mmHg"][group]
            sv = starling["SV_ml"][group]
            require(len(pv)==51 and np.all(np.diff(pv)>0) and pv[0]<=x<=pv[-1],
                    f"{name} outside supported pressure range")
            value = float(np.interp(x,pv,sv))
        elif fig in ("4","8"):
            index = round(10*x)
            require(fluid["time_s"][index]==x, f"Missing time {x}")
            value = float(fluid[name][index])
        elif fig=="9":
            value = p0*math.expm1(k*(x-v0))
        else:
            raise ValueError(fig)
        out.append((fig,name,x,y,value,value-y))
    return out


def figure_summary(rows):
    result = {}
    for fig,limit in FIG_LIMITS.items():
        values = [p for p in rows if p[0]==fig]
        peaks = {name:max(abs(p[-1]) for p in values if p[1]==name)
                 for name in sorted({p[1] for p in values})}
        result[fig] = dict(samples=len(values),passed=sum(abs(p[-1])<=limit for p in values),
                           peaks=peaks)
    return result


def save_comparison(folder,rows):
    with (folder/"comparison.csv").open("x",encoding="utf8",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["figure","series","input","reading","text_s1","error_s1","table","error_table"])
        for a,b in zip(rows["text_s1"],rows["table"]):
            require(a[:4]==b[:4], "Unpaired readings")
            writer.writerow(a+b[-2:])


def record(data,i):
    return {k:float(v[i]) for k,v in data.items()}


def landmarks(fluid):
    times = set(BREAKS)
    for name,extreme in (("Pa_mmHg",np.argmin),("HR_bpm",np.argmax),("CO_ml_s",np.argmin)):
        index = int(extreme(fluid[name][6000:30001]))+6000
        times.add(index/10)
    return [record(fluid,round(t*10)) for t in sorted(times)]


def verify(exe,source,out):
    calibration = fit(source)
    raw = out/"raw"
    raw.mkdir(parents=True)
    folder = out/"evidence"
    folder.mkdir()
    report = dict(source_sha256=SOURCE_SHA,readings_sha256=POINT_SHA,pdf_sha256=PDF_SHA,
                  tolerance=TOLERANCE,figure_limits=FIG_LIMITS,ledger_limit_ml=LEDGER,
                  steady_limit=RESIDUAL,fit_limits=FIT_TOL,fit=calibration,runs={})
    ref = {"fluid":reference.fluid(.1),"starling":reference.curves()}
    rows = {}
    for preset,constants in CONSTANTS.items():
        stats = dict(rk4={},equilibrium={})
        report["runs"][preset] = stats
        data = {}
        for mode in ("starling","fluid"):
            prior = None
            for n in (20,40):
                x = run(exe,raw,preset,mode,n)
                data[mode] = x
                subset = slice(None,None,10 if mode=="fluid" else 1)
                state = matrix(x,subset)
                detail = dict(rows=len(x["time_s"]),ledger_ml=float(x["max_residual_ml"].max()))
                if preset=="text_s1":
                    detail["dop853"] = compare(state,ref[mode][subset])
                    if mode=="fluid":
                        detail["initial_45s"] = compare(matrix(x,slice(451)),ref[mode][:451])
                if prior is not None:
                    detail["step_change"] = compare(state,prior)
                prior = state
                stats["rk4"][f"{mode}_{n}"] = detail
        curves,fluid = data["starling"],data["fluid"]
        rows[preset] = figures(curves,fluid,constants)
        stats["figures"] = figure_summary(rows[preset])
        stats["landmarks"] = landmarks(fluid)
        x = run(exe,raw,preset,"equilibrium")
        (folder/f"{preset}-equilibrium.csv").write_bytes(
            (raw/f"{preset}-equilibrium-0.csv").read_bytes().replace(b"\r\n",b"\n"))
        eq = stats["equilibrium"]
        eq["fixed_vs_600s"] = compare(matrix(x,slice(306)),matrix(curves))
        eq["closed_vs_fluid"] = compare(matrix(x,slice(-2,None)),matrix(fluid,[6000,20000]))
        if preset=="text_s1":
            eq["fixed_vs_dop853"] = compare(matrix(x,slice(306)),ref["starling"])
            eq["closed_vs_dop853"] = compare(matrix(x,slice(-2,None)),ref["fluid"][[6000,20000]])
        eq["maximum_rate"] = float(x["max_rate"].max())
        eq["ledger_ml"] = float(x["max_residual_ml"].max())
        for branch,indices in (("fixed",slice(306)),("closed",slice(306,612))):
            eq[branch] = dict(samples=306,zero_stroke=int((abs(x["SV_ml"][indices])<=1e-8).sum()),
                              negative_pressure=int((x["Pa_mmHg"][indices]<-1e-9).sum()),
                              minimum_pressure_mmHg=float(x["Pa_mmHg"][indices].min()))
    save_comparison(folder,rows)
    (folder/"results.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf8")
    return folder


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("text_s1",type=Path)
    parser.add_argument("output",type=Path,help="Fresh directory")
    args = parser.parse_args()
    result = verify(args.exe.resolve(),args.text_s1,args.output)
    from audit import check
    check(result)
