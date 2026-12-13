"""Offline checks of KS motion evidence. Does not approve a calibrated model."""
import csv
import math
import sys
from itertools import product
from pathlib import Path



def require(ok, label):
    if not ok:
        raise ValueError(label)


def check(directory):
    def read(stem, keys):
        rows = {}
        with (directory / (stem+".csv")).open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                key = tuple(row[k] for k in keys)
                require(key not in rows, key)
                for k,v in row.items():
                    if k not in {"source", "role", "case", "converged", "worst"}:
                        require(math.isfinite(float(v)), (key,k))
                rows[key] = row
        return rows

    repo = Path(__file__).resolve().parents[1]
    # Use the archived targets and tolerances, which are also available offline.
    with (repo/"ks-followup/tests.csv").open(encoding="utf-8",newline="") as f:
        limits = {r["metric"]:(float(r["paper"]),float(r["tolerance"]))
                  for r in csv.DictReader(f) if r["case"]=="full" and r["tag"]=="a_07_20000"}
    curves = {"P_LV_nrmse_pct","V_LV_nrmse_pct","Q_AV_nrmse_pct","PV_phase_nrmse_pct"}
    peaks = set(limits)-curves-{"periodic"}
    require(len(peaks)==6 and curves<=limits.keys(), "KS targets")
    with (repo.parent/"val/evidence/acceptance.csv").open(encoding="utf-8",newline="") as f:
        drift_limit, = [float(r["upper"]) for r in csv.DictReader(f)
                        if r["case"]=="ks_full" and r["metric"]=="volume_drift_mL"]

    def passed(row, keys):
        return sum(abs(float(row[k])-limits[k][0])<=limits[k][1] for k in keys)

    fit = read("coefficients", ["source"])
    win = read("windows", ["source","start_s"])
    preds = read("predictions", ["case"])
    failures = read("failures", ["case"])
    require(not set(failures) & set(preds), "failure overlap")
    sources = ("table", "simple_transfer")
    require(set(fit) == {(s,) for s in sources}, "sources")
    require(len(win)==14 and len(preds)+len(failures)==24, "case coverage")
    for s in sources:
        p = fit[s,]
        for k in ("Ke", "Ksta", "Kstv", "ratio"):
            require(0 < float(p[k+"_low"]) <= float(p[k]) <= float(p[k+"_high"]), (s,k))
        require(math.isclose(float(p["ratio"]), float(p["Ksta"])/float(p["Kstv"])), s)
        prev = 0
        windows = sorted((r for (source,_),r in win.items() if source==s),
                         key=lambda r: float(r["start_s"]))
        require(len(windows)==7 and sum(r["role"]=="fit" for r in windows)==3, s)
        for w in windows:
            require(prev <= float(w["start_s"]) < float(w["end_s"]) <= 1, s)
            prev = float(w["end_s"])
            residual = float(w["KG_mm"]) - 1000*(
                float(w["net_force_N"]) + float(w["E_LA"])*float(p["Ksta"])
                - float(w["E_LV"])*float(p["Kstv"]))/float(p["Ke"])
            require(abs(residual-float(w["residual_mm"])) < 1e-8, w)
            require((w["role"]=="fit" and abs(residual)<1e-8) or w["role"]=="test", w)
        for side, n, damping in product(("both","left"), (10000,20000),
                                        ("published","subcritical","critical")):
            key = f"{s}_{side}_{n}_{damping}"
            if (key,) in failures:
                require(0 < float(failures[key,]["invalid_at_s"]) <= 11, key)
                continue
            row = preds[key,]
            require(0<=float(row["drift_ml"])<drift_limit and int(row["KG_test_n"])==179, key)
            a,b = passed(row,peaks),passed(row,curves)
            require(a==int(row["peaks_in_limit"]) and b==int(row["curves_in_limit"]), key)
            require(row["converged"] in {"True", "False"}, key)
    if directory.resolve()==Path(__file__).resolve().parent or (directory/"cycles.csv").exists():
        stats=read("stability",["case"])
        cycles=read("cycles",["case","beat"])
        expected=set()
        for base,n in product(("table","diagnostic"),("10000","20000")):
            case=base+"_"+n
            r=stats[case,]
            first,start=int(r["first_pass"]),int(r["final_run_start"])
            require(11<first<=start<=101 and int(r["tail_pass"])==20 and
                    0<=float(r["tail_error_max"])<.001 and 0<=float(r["tail_spread_max_ml"])<1e-7,case)
            require(0<=float(r["drift_max_ml"])<drift_limit and 0<=float(r["balance_max_ml"])<1e-8,case)
            for beat in {11,first,start-1,start,20,30,40,60,80,100,120}:
                expected.add((case,str(beat)))
                row=cycles[case,str(beat)]
                ok=int(row["pass"])
                require(ok==int(float(row["error"])<.001) and
                        (beat>=first or not ok) and (beat<start or ok) and
                        (beat!=start-1 or not ok),row)
                require(passed(row,peaks)==int(row["peaks_in_limit"]),row)
                require(0<=float(row["node_balance_ml"])<=float(r["balance_max_ml"])
                        and 0<=float(row["drift_ml"])<=float(r["drift_max_ml"]),row)
                require(abs(float(row["AV_net_ml"])-float(row["PValve_net_ml"]))<=
                        float(row["spread_ml"])+1e-10,row)
            if base=="diagnostic":
                anchor=preds[f"simple_transfer_both_{n}_subcritical",]
                require(all(math.isclose(float(cycles[case,"11"][k]),float(anchor[k]),rel_tol=1e-7)
                            for k in peaks),case)
            for k in ["Q_PValve_max","Q_TV_max"]:
                lo,hi=[float(r[k+"_tail_"+z]) for z in ["min","max"]]
                avg=limits[k][0]*(1+float(r[k+"_tail_mean_error_pct"])/100)
                require(lo<=float(cycles[case,"120"][k])<=hi and lo-1e-9<=avg<=hi+1e-9,case)
        require(len(stats)==4 and set(cycles)==expected,"KS cycle coverage")
        print("KS periodicity: 4 runs through beat 120, sampled cycles and tail bounds consistent")
    print("KS motion: 2 fits, 14 windows,", len(preds), "complete,", len(failures), "failed")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent)
