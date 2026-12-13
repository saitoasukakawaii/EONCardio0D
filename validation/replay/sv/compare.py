"""Compare the original svZeroDSolver three-beat test, its archive and EON.
The steady EON example is tested separately, with no retuning or phase fit.
"""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
import statistics
import subprocess
import yaml

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "regazzoni.yaml"
if not SOURCE.exists():
    SOURCE = HERE.parents[2] / "examples/verified/regazzoni.yaml"
SCALE = 133.322
# Reference discretization has 688 steps/period. Limits below apply to every
# channel of the fixed third beat and are not clinical tolerances.
LIMIT = {"P": .5, "V": .5, "Q": 6.}  # waveform RMS, mmHg, mL, mL/s
PRESSURE = dict(LA="LA:MV", LV="LV:AV", RA="RA:TV", RV="RV:PV",
                AR_SYS="AV:AR_SYS", VEN_SYS="J0:VEN_SYS",
                AR_PUL="PV:AR_PUL", VEN_PUL="J2:VEN_PUL")
FLOW = dict(AV="LV:AV", MV="LA:MV", TV="RA:TV", PValve="RV:PV",
            AR_SYS="AR_SYS:J0", VEN_SYS="VEN_SYS:J1",
            AR_PUL="AR_PUL:J2", VEN_PUL="VEN_PUL:J3")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read_sv(rows, n, period, config):
    data = defaultdict(list)
    for row in rows:
        seq = data[row["name"]]
        require(abs(float(row["time"])-len(seq)*period/n) < 1e-8, "phase mismatch")
        x = float(row["y"])
        require(math.isfinite(x), "nonfinite sv data")
        seq.append(x)
    require(all(len(v) == n+1 for v in data.values()), "short channel")
    waves = {}
    def trace(key, factor):
        require(key in data, "missing "+key)
        return [v*factor for v in data[key][1:]]
    for name, edge in PRESSURE.items():
        waves["P_"+name] = trace("pressure:"+edge, 1/SCALE)
    for name, edge in FLOW.items():
        waves["Q_"+name] = trace("flow:"+edge, 1e6)
    for c in config["chambers"]:
        name = c["name"]
        waves["V_"+name] = trace("Vc:"+name, 1e6)
    for v in config["vessels"]:
        name = v["vessel_name"]
        waves["V_"+name] = trace("pressure:"+PRESSURE[name],
                                  1e6*v["zero_d_element_values"]["C"])
    return waves


def eon(exe, out, period, beats=None, n=5504):
    out.mkdir(exist_ok=True, parents=True)
    cmd = [exe, SOURCE, "--out", out, "--steps", str(n)]
    if beats is not None:
        cmd += ["--cycles", str(beats)]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, timeout=90)
    if proc.returncode and not (beats and proc.returncode == 2):
        proc.check_returncode()
    s = json.loads(proc.stdout)
    require(s["cycles"] == beats if beats else s["converged"], str(s))
    require(s["volume_max_drift_ml"] < 1e-7, "conservation")
    data = defaultdict(list)
    with (out/"regazzoni.csv").open() as f:
        for i,row in enumerate(csv.DictReader(f), 1):
            require(abs(float(row["phase_s"])-period*i/n)<1e-10, "bad EON phase")
            for k,v in row.items():
                require(math.isfinite(float(v)), "bad EON data")
                data[k].append(float(v))
    require(len(data["phase_s"])==n, "incomplete EON output")
    print("EON", out.name, json.dumps(s), flush=True)
    return s, data


def compare(out, label, test, ref, factor):
    maxima = dict.fromkeys(LIMIT, 0.)
    bad = []
    with (out/(label+".csv")).open("w",newline="") as f:
        w = csv.writer(f)
        w.writerow(["channel","rmse","max_abs","mean_test","mean_reference"])
        for k, b in ref.items():
            a = test[k][factor-1::factor]
            require(len(a)==len(b), "wrong length for "+k)
            diff = [abs(x-y) for x,y in zip(a,b)]
            rms = math.sqrt(statistics.fmean(x*x for x in diff))
            w.writerow([k,rms,max(diff),statistics.fmean(a),statistics.fmean(b)])
            maxima[k[0]] = max(maxima[k[0]],rms)
            bound = (1.e-4 if label=="native_archive" else LIMIT[k[0]])
            if rms > bound:
                bad.append((k,rms,bound))
    print("RMS",label,len(ref),json.dumps(maxima),flush=True)
    return bad


def run(args):
    out = args.out
    out.mkdir(parents=True,exist_ok=True)
    src = args.cases/"closed_loop_two_hill.json"
    cfg = json.loads(src.read_text())
    settings = cfg["simulation_parameters"]
    t = settings["cardiac_period"]
    n = settings["number_of_time_pts_per_cardiac_cycle"]-1
    require(n==688 and settings["number_of_cardiac_cycles"]==3, "wrong upstream version")
    raw = json.loads((args.cases/"results"/("result_"+src.name)).read_text())
    archive = read_sv(({k:v[i] for k,v in raw.items()} for i in raw["name"]), n, t, cfg)
    require(len(archive)==24, "expected 24 reference variables")
    _, sample = eon(args.eon, out/"third", t, 3)
    bad = compare(out, "third_archive", sample, archive, 8)
    if args.sv:
        target = out/"native.csv"
        subprocess.run([args.sv,src,target],check=True,timeout=60,stdout=subprocess.DEVNULL)
        with target.open() as f:
            native = read_sv(csv.DictReader(f), n, t, cfg)
        bad += compare(out, "native_archive", native, archive, 1)
        bad += compare(out, "third_native", sample, native, 8)
    s, regular = eon(args.eon,out/"periodic",t)
    fine, _ = eon(args.eon,out/"half_step",t,n=11008)
    require(abs(s["AV_ml_per_beat"]-fine["AV_ml_per_beat"]) < .01,"step sensitivity")
    require(abs(s["AV_ml_per_beat"]-s["pulmonic_ml_per_beat"]) < .01,"output imbalance")
    require(not bad, f"failed reference comparisons {bad}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cases",type=Path,required=True)
    p.add_argument("--eon",type=Path,required=True)
    p.add_argument("--sv",type=Path)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args())
