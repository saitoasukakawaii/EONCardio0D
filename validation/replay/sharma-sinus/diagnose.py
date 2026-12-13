"""Sharma Fig. 2a. Separate absolute pressure, phase and post-closure ringing."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = Path("results/sinus")
sys.path.insert(0, str(ROOT/"validation/val"))
import stiff

with (HERE/"fig2a.csv").open() as f:
    samples = list(csv.DictReader(f))
region = np.array([p["region"] for p in samples])
time = (np.array([float(p["x"]) for p in samples])-116.67)/494.26
pressure = (580.48-np.array([float(p["y"]) for p in samples]))/3.2358
score = region != "overlap"
ripples = (region=="trough") | (region=="crest")
tr = time[region=="trough"]
cr = time[region=="crest"]
swing = pressure[region=="crest"]-pressure[region=="trough"]
# Predeclared figure resolution screens. Independent checks enforce numerical tolerances.
limits = {"absolute":2., "timing_ms":3., "period_ms":1., "swing":1.}
cases = ("sharma","fine","bounded","kv35","pun0","AO_L90","AO_L110","AO_R90","AO_R110")


def simulate(name):
    cfg = yaml.safe_load((ROOT/"examples/sharma.yaml").read_text())
    m = {x["name"]:x for x in cfg["modules"]}
    if name=="fine":
        cfg["steps_per_cycle"] *= 2
    if name=="bounded":
        cfg["leaflet_contact"]="bounded"
    if name=="kv35":
        m["AV"]["Kv"]=3.5
    if name=="pun0":
        for x in cfg["modules"]:
            if x["type"]=="Chamber":
                x["Pext"]=0
    if name.startswith("AO_"):
        m["AO"][name[3]] *= float(name[4:])/100.
    path = OUT/(name+".yaml")
    path.write_text(yaml.safe_dump(cfg,sort_keys=False))
    result = subprocess.run(["build/eon-cardio0d",path,"--out",OUT],
                            text=True,capture_output=True)
    if result.returncode not in [0,2]:
        raise RuntimeError(result.stderr)
    info = json.loads(result.stdout)
    if info["cycles"]!=30 or info["volume_max_drift_ml"]>1e-7:
        raise ValueError(info)
    with (OUT/(name+".csv")).open() as stream:
        keys = stream.readline().strip().split(",")
        data = np.loadtxt(stream,delimiter=",")
    if not np.isfinite(data).all() or len(data)!=cfg["steps_per_cycle"]:
        raise ValueError(name)
    y = dict(zip(keys,data.T))
    # Sinus capacitor identity. Mean_Q denotes the RK stage-averaged flux.
    err = np.diff(y["P_AO"])*.08-(y["Mean_Q_AV"]-y["Mean_Q_AO"])[1:]/len(data)
    if np.max(abs(err))>1e-9:
        raise ValueError("AO mass balance")
    return y


def rmse(x):
    return np.sqrt(np.mean(x*x))


def features(name,y,points):
    t,p,q=y["phase_s"],y["P_AO"],y["Q_AV"]
    close=np.flatnonzero((t>.25)&(q<0))[-1]+1
    i = np.flatnonzero(np.diff(np.sign(np.diff(p)))>0)+1
    j = np.flatnonzero(np.diff(np.sign(np.diff(p)))<0)+1
    minima = i[(i>=close)&(t[i]<.46)][:5]
    maxima = j[(j>minima[0])&(t[j]<.46)][:5] if len(minima) else []
    diff = np.interp(time,t,p)-pressure
    for k in range(len(time)):
        points.writerow([name,region[k],time[k],pressure[k],diff[k]+pressure[k],diff[k]])
    sv = np.trapz(q,t) if not hasattr(np,"trapezoid") else np.trapezoid(q,t)
    result = [name,p.min(),p.max(),sv,q.min(),1000*t[close],rmse(diff[score]),
              diff[score].mean(),rmse(diff[ripples]),rmse(diff[region=="tail"])]
    if len(maxima)!=5 or len(minima)!=5 or np.any(maxima<=minima):
        return result+[""]*6+[0]
    per = 1000*np.mean(np.diff(t[minima]))
    lag = 1000*np.r_[t[minima]-tr,t[maxima]-cr]
    a = p[maxima]-p[minima]
    good = (result[6]<=limits["absolute"] and max(abs(lag))<=limits["timing_ms"]
            and abs(per-1000*np.diff(tr).mean())<=limits["period_ms"]
            and max(abs(a-swing))<=limits["swing"])
    for k in range(5):
        print("RIPPLE",",".join(map(str,[name,k+1,t[minima[k]],p[minima[k]],t[maxima[k]],p[maxima[k]],a[k]])))
    return result+[per,lag.mean(),max(abs(lag)),a[0],a[-1],max(abs(a-swing)),int(good)]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    header = "case min max net reverse_peak closed_ms rmse bias oscillation_rmse tail_rmse period_ms lag_ms max_timing_ms a1 a5 max_swing_error match"
    with (OUT/"features.csv").open("w") as a,(OUT/"points.csv").open("w") as b:
        rows,points = csv.writer(a),csv.writer(b)
        rows.writerow(header.split())
        points.writerow("case region phase_s paper_mmHg eon_mmHg difference_mmHg".split())
        for name in cases:
            y = simulate(name)
            if name=="sharma":
                base=y
            row = features(name,y,points)
            rows.writerow(row)
            print("FEATURE",",".join(map(str,row)))
        _, signal = stiff.read_beat(OUT,"sharma")
        ref,_ = stiff.integrate(signal,True,"Radau")
        ref["phase_s"] = signal["phase_s"]
        row = features("Radau",ref,points)
        rows.writerow(row)
        print("FEATURE",",".join(map(str,row)))
    for key in ("P_AO","P_SA"):
        err = base[key]-ref[key]
        print("RADAU",key,rmse(err),max(abs(err)))
        if max(abs(err))>.05:
            raise ValueError(key)
    t=base["phase_s"]
    pick = (np.arange(1,len(t)+1)%40==0) | ((t>=.30)&(t<.455)&(np.arange(1,len(t)+1)%5==0))
    for row in zip(*(base[key][pick] for key in "phase_s P_AO P_SA P_LV Q_AV Q_AO".split())):
        print("WAVE",",".join("%.8g"%x for x in row))


if __name__=="__main__":
    main()
