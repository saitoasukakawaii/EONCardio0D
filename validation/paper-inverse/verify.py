"""Recompute scores from native traces, without rewriting original verdicts."""
import argparse
import csv
import math
from pathlib import Path
import statistics
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/"pulsatile-wk"))
import replay as wk

# Bandoła (2016), Table 4, never passed to the optimizer.
RATES = {
    50: (131.34, 58.77), 60: (122.55, 60.80), 70: (115.77, 61.95),
    80: (110.42, 62.71), 90: (106.05, 63.16), 100: (102.47, 63.55),
    110: (99.45, 63.75), 120: (96.87, 63.93), 130: (94.62, 64.10), 140: (92.68, 64.26)
}
METRICS = "SBP DBP MAP PP SV CO".split()
NAMES = ("nominal", "linear", "compliant", "stiff", "reflux", "arteriosclerosis")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def number(value):
    x = float(value)
    require(math.isfinite(x), "nonfinite result")
    return x


def parameters(folder):
    fits = read(folder/"fits.csv")
    trials = read(folder/"trials.csv")
    models = {"rate_start": ["R","C","P0"], "rc": ["R", "C"], "rcr": ["R", "C"], "varanis": ["R6"], "mynard": ["Mst"]}
    require({r["model"] for r in fits} == {r["model"] for r in trials} == set(models), "models")
    result = {}
    for name, keys in models.items():
        group = [r for r in fits if r["model"] == name]
        steps = [r for r in trials if r["model"] == name]
        require([r["parameter"] for r in group] == keys and len(steps)>1, name)
        require([int(s["evaluation"]) for s in steps] == list(range(1, len(steps)+1)), "calls")
        best = min(steps, key=lambda s: number(s["loss"]))
        require(0 <= number(best["loss"]) < number(steps[0]["loss"]), "no improvement")
        for i, row in enumerate(group, 1):
            x = number(row["estimate"])
            require(row["stop"] == "converged" and int(row["calls"]) == len(steps)
                    and number(row["lower"]) < x < number(row["upper"])
                    and number(best[f"x{i}"]) == x and number(best["loss"]) == number(row["loss"])
                    and math.isclose(number(steps[0][f"x{i}"]), number(row["start"])), row)
        result[name] = [number(r["estimate"]) for r in group]
    return result


def score(model, case, metric, role, value, target, limit):
    error = number(value)-number(target)
    return dict(model=model, case=case, metric=metric, role=role, value=value,
                target=target, delta=error, limit=limit, passed=abs(error)<=limit)


def varanis(folder):
    known = read(ROOT/"replay/arteries/summary.csv")
    rows = read(folder/"varanis.csv")
    require([(r["case"], int(r["stride"])) for r in rows] ==
            [(name, s) for name in NAMES for s in (4, 8)], "missing case or grid")
    for name in NAMES:
        for stride in (4, 8):
            raw = read(folder/f"{name}-{stride}.csv")
            beats = [[] for _ in range(10)]
            for i, r in enumerate(raw):
                t = number(r["time_s"])
                require(abs(t-(21600+i)*30/29999)<1e-10 and 21.6<=t<29.6, "time grid")
                beats[int(t/.8)-27].append((number(r["pressure"]), number(r["lv_volume"])))
            require(len(raw)==8000, "samples")
            values = []
            for b in beats:
                p, v = zip(*b)
                sv = max(v)-min(v)
                values.append([max(p), min(p), statistics.fmean(p), max(p)-min(p), sv, .075*sv])
            pred = [statistics.fmean(column) for column in zip(*values)]
            row, = [r for r in rows if r["case"] == name and int(r["stride"]) == stride]
            require(all(abs(number(row[k])-v)<1e-9 for k,v in zip(METRICS,pred)), "summary")
            if stride == 4:
                coarse = pred
        require(max(abs(a-b) for a,b in zip(coarse,pred))<.001, "refinement")
        for k, x in zip(METRICS, pred):
            ref, = [r for r in known if r["case"] == name and r["metric"] == k]
            role = ("fit" if k in ("SBP","DBP","SV") else "derived") if name=="nominal" else "holdout"
            yield score("varanis", name, k, role, x, number(ref["target"]), number(ref["limit"]))


def mynard(folder, mst):
    raw = read(folder/"mynard.csv")
    reference = [r for r in read(ROOT/"replay/mynard2012/fig4.csv") if r["case"]=="severe"]
    require(len(raw)==len(reference)==204, "valve samples")
    errors = {"fit": [], "holdout": []}
    z = 0.
    for i,(r, ref) in enumerate(zip(raw, reference)):
        dp = number(ref["dp_mmHg"])
        require(int(r["index"]) == i and dp==number(r["dp"]) and
                number(r["observed"])==number(ref["area_cm2"]), "valve input")
        if i:
            for j in range(64):
                p = last+(dp-last)*(j+.5)/64
                target = float(p>=0)
                z = target+(z-target)*math.exp(-abs(p)*1333.22*.0002*.4/(148*64))
        last = dp
        predicted = number(r["native"])
        require(abs(predicted-6.8*mst*z)<1e-7 and abs(predicted-number(r["exact"]))<1e-7, "area")
        role = "fit" if i<137 else "holdout"
        require(r["role"]==role, "valve split")
        errors[role].append(abs(predicted-number(r["observed"])))
    errors["all"] = errors["fit"]+errors["holdout"]
    for role, subset in errors.items():
        for label, scale in (("published",1.02),("fitted",6.8*mst)):
            yield score("mynard", "severe", "MAE/"+label, role, statistics.fmean(subset)/scale, 0., .05)


def bandola(folder, exe, model, r, c, start=None):
    for rate, targets in [(None,wk.TABLE3), *RATES.items()]:
        if start is not None and rate is None:
            continue
        period = .7 if rate is None else 60/rate
        params = (False, period*.4, 207.49, r, c)
        initial = wk.periodic(period, *params) if start is None else start
        label = str(rate) if rate else "table3"
        for n in ([1120,2240] if rate is None else [2240]):
            data = " ".join(map(str, (0,period,*params[1:],.05,initial,n)))+"\n"
            path = folder/f"{model}-{label}-{n}.csv"
            if exe:
                proc = subprocess.run([exe], input=data, capture_output=True, text=True, check=True, timeout=30)
                path.write_text(proc.stdout)
            raw = read(path)
            require(len(raw)==n, "windkessel grid")
            trace = [initial]
            for i, row in enumerate(raw,1):
                t = period*i/n
                mid = period*(i-.5)/n
                flow = 207.49*math.sin(math.pi*mid/params[1]) if mid<params[1] else 0.
                pc, pin = number(row["p_rc"]), number(row["p_rcr"])
                require(abs(number(row["time_s"])-t)<1e-10 and abs(number(row["q_in"])-flow)<1e-8
                        and abs(pc-wk.pressure(t,initial,*params))<.001
                        and abs(pin-pc-.05*flow)<1e-8 and abs(number(row["residual_ml"]))<1e-8
                        and abs(number(row["q_out"])-pc/r)<1e-8
                        and abs(number(row["volume_ml"])-pc*c)<1e-8, (model,label,i))
                trace.append(pc if model=="rc" else pin)
            pred = max(trace), min(trace)
            if n==1120:
                coarse = pred
        if rate is None:
            require(max(abs(a-b) for a,b in zip(coarse,pred))<.05, "pressure refinement")
        role = "fit" if rate is None else "transfer"
        if start is not None:
            role = "rate_fit" if rate%20 == 10 else "rate_holdout"
        for metric, x, target in zip(("max","min"),pred,targets):
            yield score(model,label,metric,role,x,target,wk.PAPER_MMHG)


def export_configs(dest, r6):
    dest.mkdir(exist_ok=True)
    for name in NAMES:
        text = (ROOT/"replay/arteries/native"/(name+".yaml")).read_text()
        key = "name: Qpa, from: PA, to: PUL, R: 0.003761,"
        require(text.count(key)==1, "unexpected Qpa")
        text = text.replace(key, key.replace("0.003761", str(r6)))
        body = text[text.index("integrator:"):]
        (dest/(name+".yaml")).write_text(
            f"# Exploratory calibration. R6 estimated from nominal SBP, DBP and SV.\n"
            f"title: Varanis - {name} - EONOpt calibrated R6\n"+body)


def verify(folder, exe=None):
    params = parameters(folder)
    scores = list(varanis(folder)) + list(mynard(folder,*params["mynard"]))
    for model in ("rc","rcr","rate_start"):
        scores.extend(bandola(folder,exe,model,*params[model]))
    with (folder/"scores.csv").open("w",newline="") as f:
        w = csv.DictWriter(f,list(scores[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(scores)
    # Freeze the unresolved transfer as a separate regression category.
    for role, count in (("rate_fit", 9), ("rate_holdout", 8)):
        require(sum(s["passed"] for s in scores if s["role"]==role)>=count, role)
    for model in params:
        for role in ("fit","derived","holdout","all","transfer","rate_fit","rate_holdout"):
            group = [s for s in scores if s["model"]==model and s["role"]==role]
            if group:
                print(model,role,sum(s["passed"] for s in group),"/",len(group))
    require(all(s["passed"] for s in scores if s["role"] not in ("transfer","rate_fit","rate_holdout")), "calibration regression")
    export_configs(folder/"calibrated", *params["varanis"])
    return scores


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--wk", type=Path, help="generate native Windkessel traces")
    parser.add_argument("--strict",action="store_true",help="require all exploratory rate transfers too")
    args = parser.parse_args()
    scores = verify(args.directory,args.wk.resolve() if args.wk else None)
    if args.strict and not all(s["passed"] for s in scores):
        raise SystemExit(2)
