"""Validate every beat and emit compact summaries of the two uninterrupted trajectories."""
import csv
import math
from pathlib import Path
import sys

import yaml

HERE = Path(__file__).resolve().parent
VAL = HERE.parents[1]/"val"
LIM = yaml.safe_load((VAL/"criteria.yaml").read_text())
NUM, LIT = LIM["numerical"], LIM["literature"]


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def need(ok, key):
    if not ok:
        raise ValueError(key)


def summarize(folder):
    pred = {r["case"]: r for r in rows(HERE/"predictions.csv")}
    prior = {r["case"]: r for r in rows(VAL/"evidence/literature/metrics.csv")}
    history, summary = [], []
    for model in ["table", "diagnostic"]:
        for n in [10000,20000]:
            key = f"{model}_{n}"
            trace = rows(folder/(key+".csv"))
            need(len(trace)==120, key)
            if model=="table":
                anchor = prior["ks_full" if n==10000 else "ks_full_half_dt"]
            else:
                anchor = pred[f"simple_transfer_both_{n}_subcritical"]
            for k in LIT["ks_full"]:
                need(math.isclose(float(trace[10][k]), float(anchor[k]), rel_tol=1e-7), (key,k))
            for i,r in enumerate(trace,1):
                for k,v in r.items():
                    if k=="worst" or (k=="error" and i==1):
                        continue
                    need(math.isfinite(float(v)), (key,i,k))
                need(i==int(r["beat"]), (key,i))
                need((i>1 and float(r["error"])<.001)==bool(int(r["pass"])), (key,i))
                need(0 <= float(r["drift_ml"]) < NUM["volume_drift_mL"], (key,i))
                need(0 <= float(r["node_balance_ml"]) < NUM["algebraic_and_balance"], (key,i))
                need(abs(float(r["AV_net_ml"])-float(r["PValve_net_ml"])) <=
                     float(r["spread_ml"])+1e-11, (key,i))
            good = [int(r["beat"]) for r in trace[1:] if int(r["pass"])]
            first = min(good, default=0)
            last_fail = max(i for i in range(1,121) if i not in good)
            start = last_fail+1 if last_fail<120 else 0
            chosen = {11,first,start,last_fail,20,30,40,60,80,100,120} - {0,1}
            for i in sorted(chosen):
                r = trace[i-1]
                within = sum(abs(float(r[k])/ref-1)*100 <= LIT["peak_error_pct"]
                             for k,ref in LIT["ks_full"].items())
                history.append(dict(case=key, **r, peaks_in_limit=within))
            tail = trace[-20:]
            p = dict(case=key, first_pass=first, final_run_start=start,
                     later_failures=0 if not first else 121-first-len(good),
                     drift_max_ml=max(float(r["drift_ml"]) for r in trace),
                     balance_max_ml=max(float(r["node_balance_ml"]) for r in trace),
                     tail_pass=sum(int(r["pass"]) for r in tail),
                     tail_error_max=max(float(r["error"]) for r in tail),
                     tail_spread_max_ml=max(float(r["spread_ml"]) for r in tail))
            for k in ["Q_PValve_max","Q_TV_max"]:
                v = [float(r[k]) for r in tail]
                p[k+"_tail_min"],p[k+"_tail_max"] = min(v),max(v)
                p[k+"_tail_mean_error_pct"] = 100*(sum(v)/len(v)/LIT["ks_full"][k]-1)
            summary.append(p)
    for stem, data in (("cycles",history),("stability",summary)):
        with (folder/(stem+".csv")).open("w", newline="") as f:
            w = csv.DictWriter(f, list(data[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(data)
    print("Checked 480 beats, 10 node balances per beat and beat-11 anchors")


if __name__=="__main__":
    summarize(Path(sys.argv[1]))
