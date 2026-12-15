"""Offline integrity check of archived comparisons. Does not execute a solver."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT.parents[1] / "examples" / "verified"


def require(condition, context):
    if not condition:
        raise ValueError(f"Invalid replay evidence: {context}")


def table(path, keys, count):
    with (ROOT / path).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == count and len({tuple(r[k] for k in keys.split()) for r in rows}) == count, path)
    return rows


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def number(value):
    result = float(value)
    require(math.isfinite(result), value)
    return result


def close(a, b):
    return math.isclose(number(a), number(b), rel_tol=1e-8, abs_tol=1e-10)


# Independent transcription of validation/val/criteria.yaml. Keep the offline
# audit standard-library only and separate from the verdict generator.
PEAK_LIMIT = 5
CURVE_LIMIT = 10
KS_TARGETS = {
    "ks_simple": dict(P_LV_max=117.4, Q_AV_max=920.8, Q_MV_max=744.6,
                      Q_PValve_max=695.5, Q_TV_max=665.5),
    "ks_full": dict(P_LV_max=102.7, Q_AV_max=1183.6, Q_MV_max=851.4,
                    Q_PValve_max=879.4, Q_TV_max=911.4, KG_left_min_mm=-29.1),
}
SHARMA_RANGES = {"P_LV_max": (115, 120), "AV_net_mL": (51.7, 85.7), "PP_AO": (33.2, 52.4)}


def val_replay(directory):
    """Rebuild the 28 original decisions and isolate archived scalar changes."""
    def rows(name, keys, group=None):
        with (directory / name).open(encoding="utf-8-sig", newline="") as stream:
            result = {}
            for row in csv.DictReader(stream):
                if group and row["group"] != group:
                    continue
                key = tuple(row[k] for k in keys)
                require(key not in result, ("duplicate", name, key))
                result[key] = row
            return result

    metrics = rows("literature/metrics.csv", ["case"])
    curves = rows("curves.csv", ["case", "channel"])
    paper = rows("acceptance.csv", ["case", "metric"], "paper")
    counts, changes = {}, []

    def check(case, name, value, lo, hi):
        key = case, name
        require(key in paper, ("missing", key))
        row = paper.pop(key)
        passed = lo <= value <= hi
        require(number(row["lower"]) == lo and number(row["upper"]) == hi
                and math.isclose(number(row["value"]), value, rel_tol=1e-12, abs_tol=1e-12)
                and row["status"] == ("PASS" if passed else "FAIL"), key)
        counts[case] += int(passed)

    for case in (*KS_TARGETS, "sharma"):
        counts[case] = 0
        base = metrics[case,]
        half = metrics[case+"_half_dt",]
        ks = case in KS_TARGETS
        require(base["beat"] == ("11" if ks else "30") and half["beat"] == base["beat"]
                and base["norm"] == half["norm"] == "peak"
                and number(base["dt_s"]) == 2*number(half["dt_s"]) > 0, case)
        variants = [("half_dt", half)]
        if ks:
            require(base["periodic"] in ("False", "True"), case)
            check(case, "nonperiodic_beat11", int(base["periodic"] == "False"), 0, 0)
            later = metrics[case+"_extended",]
            require(int(later["beat"]) > 11 and later["periodic"] == "True"
                    and later["norm"] == "peak" and number(later["dt_s"]) == number(base["dt_s"]), case)
            variants.append(("extended", later))
        for name in KS_TARGETS[case] if ks else SHARMA_RANGES:
            x = number(base[name])
            if ks:
                target = KS_TARGETS[case][name]
                radius = PEAK_LIMIT*abs(target)/100
                lo, hi = target-radius, target+radius
                check(case, name+"_error_pct", 100*abs(x/target-1), 0, PEAK_LIMIT)
            else:
                lo, hi = SHARMA_RANGES[name]
                check(case, name, x, lo, hi)
            for kind, variant in variants:
                y = number(variant[name])
                changes.append(dict(case=case, metric=name, variant=kind, beat=int(variant["beat"]),
                                    baseline=x, comparison=y, delta=y-x, lower=lo, upper=hi,
                                    baseline_gap=max(0, lo-x, x-hi), comparison_gap=max(0, lo-y, y-hi)))
        for channel in ("P_LV", "V_LV", "Q_AV", "PV_phase"):
            score = number(curves[case, channel]["nrmse_pct"])
            require(score >= 0, (case, channel))
            check(case, channel+"_nrmse_pct", score, 0, CURVE_LIMIT)
    require(not paper, ("unexpected paper metrics", list(paper)))
    return counts, changes


def example_matches(canonical, published):
    require((ROOT / canonical).read_bytes() == (EXAMPLES / published).read_bytes(), published)


def cvsim():
    example_matches("cvsim6/cvsim6.yaml","cvsim6.yaml")
    summary=read("cvsim6/summary.json")
    require(summary["converged"] and summary["cycles"]==24 and
            0<=number(summary["volume_max_drift_ml"])<1e-7,"CVSim-6 rest")
    primary=table("cvsim6/metrics.csv","clock signal",48)
    aligned=table("cvsim6/aligned-metrics.csv","clock signal",24)
    expected={p+"_"+k for p in "PV" for k in "LV SA SV RV PA PV".split()}
    expected.update(p+"_"+k for p in "QI" for k in "AV SYS TV PUL LUNG MV".split())
    for data,mode in ((primary,"paced"),(primary,"native"),(aligned,"native")):
        rows=[r for r in data if r["clock"]==mode]
        require({r["signal"] for r in rows}==expected,mode)
        for r in rows:
            key=r["signal"]
            limit={"P":.005,"V":.005,"Q":.3,"I":.01}[key[0]]
            passed=number(r["rmse"])<=limit
            require(0<=number(r["rmse"])<=number(r["max_abs"]) and
                    close(r["rmse_limit"],limit) and int(passed)==int(r["within"]),key)
            if key.startswith("I_"):
                require(abs(abs(number(r["ref_mean"])-number(r["eon_mean"]))-number(r["rmse"]))<2e-8,key)
            if data is aligned or mode=="paced":
                require(passed,"CVSim "+key)
    for i,r in enumerate(table("cvsim6/timing.csv","beat",24),1):
        require(int(r["beat"])==i and close(number(r["clock_s"])*1000,r["offset_ms"]),i)
    print("CVSim-6: 24/24 paced and 24/24 with native clock input. Mixed clocks:",
          sum(int(r["within"]) for r in primary if r["clock"]=="native"),"/24")


def followup_checks():
    """Keep diagnostics reproducible without treating a fitted input as a pass."""
    import runpy
    motion = ROOT/"ks-motion"
    ar = ROOT/"ks-regurgitation"
    runpy.run_path(str(motion/"check.py"))["check"](motion)
    for filename in ("check.py","periods.py"):
        runpy.run_path(str(ar/filename))["check"](ar)
    runpy.run_path(str(ar/"stopping.py"))["verify"](
        table("ks-regurgitation/stopping.csv","steps required limit",7))

    # Recalculate the volume differences and check that the same inferred
    # source coefficient is used without refitting on normal and severe cases.
    for r in table("mynard-volume/lv.csv","case pixel",107):
        require(abs((392-number(r["row"]))/1.94-number(r["p_lv_mmHg"]))<.00027,r)
    residuals={}
    for r in table("mynard-volume/balance.csv","case",4):
        e=number(r["av_ml"])-number(r["lv_ml"])-number(r["lvot_ml"])
        require(abs(e-number(r["residual_ml"]))<1e-6 and
                number(r["residual_min_ml"])<=e<=number(r["residual_max_ml"]),r)
        residuals[r["case"]]=e
    require(set(residuals)=={"normal","mild","severe_0.15","severe_0.10"},"Mynard cohorts")
    for r in table("mynard-volume/transfer.csv","case end_px",5):
        require(r["case"] in residuals and r["case"]!="mild" and r["start_px"]=="92",r)
        for col,key in (("table","table"),("mild_based","mild")):
            require(abs(number(r["av_ml"])-number(r[col+"_ml"])-number(r["residual_"+key+"_ml"]))<1e-6,r)
    source=table("mynard-volume/source.csv","case include_storage_flow",8)
    for flag in ("0","1"):
        rows=[r for r in source if r["include_storage_flow"]==flag]
        require({r["case"] for r in rows}==set(residuals) and
                len({number(r["inferred_ks_s_ml"]) for r in rows})==1,flag)
        for r in rows:
            require(all(math.isfinite(float(v)) for k,v in r.items() if k!="case"),r)
            require(abs(residuals[r["case"]]-number(r["table_end_ml"]))<1e-5,r)
            if r["case"]=="mild":
                require(abs(number(r["inferred_end_ml"]))<1e-6,r)
    print("Mynard: four integrated windows, five transfers, two source-resistance hypotheses")

    # Round-trip the complete digitization, fixed-clock samples and endpoints.
    fig=ROOT/"varanis-figure"
    comp=runpy.run_path(str(fig/"compare.py"))
    wave,pp=comp["analyze"](comp["readings"](),table("varanis-figure/samples.csv","panel source x",2256))
    closure=runpy.run_path(str(fig/"diastole.py"))["test"]()
    for name,keys,rows in [("wave","quantity source",wave),("extrema","b_milli beat source",pp),
                          ("diastole","source beat",closure)]:
        archived=table("varanis-figure/"+name+".csv",keys,len(rows))
        for row,calc in zip(archived,rows):
            require(len(row)==len(calc),name)
            for a,b in zip(row.values(),calc):
                require(a==b if isinstance(b,str) else close(a,b), (name,a,b))
    for r in closure:
        if r[0]!="figure":
            require(abs(r[9])<1e-4,r)
    print("Varanis Fig. 13: 1208 digitized columns, 2256 native samples, six diastolic balances")


def followups():
    followup_checks()
    import runpy
    runpy.run_path(str(ROOT/"ks-followup/check.py"))["check"](ROOT/"ks-followup")
    runpy.run_path(str(ROOT/"lechuga-followup/check.py"))["main"](ROOT/"lechuga-followup")
    for r in table("mynard-followup/metrics.csv","mst length_cm",6):
        require(0<=number(r["max_dq"])<.001 and 0<=number(r["max_dV"])<1e-4,r["mst"])
    for r in table("liang-followup/summary.csv","case phase",42):
        require(0<=number(r["algebra_max"])<1e-8 and
                (r["phase"]!="held" or int(r["n"])==78),r["case"])
    for r in table("varanis-pulmonary/metrics.csv","source b",8):
        require(close(number(r["A"])*math.exp(-15*number(r["b"])),2.67)
                and close(number(r["pmax"])-number(r["pmin"]),r["pp_pul"])
                and 0<=number(r["drift"])<1e-7,r["source"])
    for r in table("varanis-pulmonary/numeric.csv","source b scheme",10):
        require(0<=number(r["max_pressure_or_volume"])<=.05 and
                0<=number(r["max_peak_flow"])<=.5,r["source"])
    n_missing=0
    for r in table("af-followup/rr.csv","arm",3):
        if r["arm"]!="black":
            require(int(r["n"])==5000 and 0<=number(r["lv_residual_mL"])<1e-8
                    and 0<=number(r["drift_mL"])<1e-6,r["arm"])
            n_missing+=int(r["fallback_beats"])
    for r in table("af-followup/absent.csv","arm beat",n_missing):
        require(abs(number(r["AV_net_ml"]))<1e-10 and
                close(r["MV_net_ml"],r["delta_lv_ml"]),r["beat"])
    for r in table("af-followup/outcomes.csv","arm definition",6):
        for k,limit in [("EF_mean",.05),("CO_sd",.2)]:
            require(int(abs(number(r[k])/number(r["paper_"+k])-1)<=limit)==int(r[k+"_ok"]),k)
    for r in table("af-followup/trends.csv","metric",37):
        if r["table1"] in ("+","-"):
            sign=1 if r["table1"]=="+" else -1
            require(number(r["eon_change_pct"])*sign>0 and r["sign_matches"]=="1",r["metric"])

    folder=ROOT/"sharma-joint"
    require((folder/"joint_fit.yaml").read_bytes()==(EXAMPLES.parent/"joint_sharma.yaml").read_bytes(),
            "Sharma fit changed")
    for r in table("sharma-joint/invariance.csv","case channel",147):
        require(number(r["expected"])==(-5 if r["channel"]=="V_LV" else 0)
                and 0<=number(r["max_error"])<1e-4,r["channel"])
    for r in table("sharma-joint/radau.csv","channel",38):
        limit={"P_LV":.05, "V_LV":.05, "Q_AV":1., "Q_MV":1.}.get(r["channel"],math.inf)
        require(0<=number(r["rmse"])<limit and number(r["rmse"])<=number(r["max_abs"]),r["channel"])
    raw=table("sharma-joint/mitral.csv","case t_s",308)
    raw+=table("sharma-joint/mitral_new.csv","case t_s",44)
    base=table("sharma-joint/scores.csv","case",7)
    calibrated=table("sharma-joint/verified.csv","n",2)
    for r in base+calibrated:
        if r["case"]!="joint_80000":
            selected=[z for z in raw if z["case"]==r["case"]]
            require(len(selected)==44,r["case"])
            ref=[number(z["reference"]) for z in selected]
            sse=sum((number(z["native"])-number(z["reference"]))**2 for z in selected)
            require(close(100*math.sqrt(sse/44)/(max(ref)-min(ref)),r["MV_pct"]),r["case"])
        count=sum(lo<=number(r[k])<=hi for k,lo,hi in [
            ("LV_peak",115,120),("net",51.7,85.7),("PP",33.2,52.4)])
        count+=sum(0<=number(r[k+"_pct"])<=10 for k in ("P","V","Q","PV"))
        require(count==int(r["old7"]) and int(0<=number(r["MV_pct"])<=10)==int(r["mitral_ok"]),r["case"])
    for r in calibrated:
        require(int(r["n"]) in (40000,80000) and r["old7"]=="7" and
                all(r[k]=="1" for k in ("mitral_ok","sinus_ok","numerical")) and
                0<=number(r["max_pressure"])<=.05 and 0<=number(r["expm_max"])<1e-6
                and abs(number(r["radau_ms"])-number(r["native_ms"]))<=.1,r["case"])
    old=next(r for r in base if r["case"]=="original")
    counts, changes = val_replay(ROOT.parent/"val/evidence")
    require(counts["sharma"] == int(old["old7"]), "VAL cross-check")
    print("Original KS 2006a and Sharma VAL:", sum(counts.values()),
          "/28", counts, "Sharma mitral NRMSE %:", round(number(old["MV_pct"]), 3))
    for kind in ("half_dt", "extended"):
        failed = [r for r in changes if r["variant"] == kind and r["baseline_gap"] > 0]
        print(kind, "scalar misses remaining:", sum(r["comparison_gap"] > 0 for r in failed),
              "/", len(failed))
    return sum(counts.values()) == 28 and bool(int(old["mitral_ok"]))


def verified():
    cvsim()
    example_matches("physiome/shi_hose_2009.yaml", "shi_hose_2009.yaml")
    example_matches("sv/regazzoni.yaml", "regazzoni.yaml")
    sv = read("sv/evidence.json")
    cases = sv["steady"]
    require(len(cases) == 7 and set(cases) == {p.stem for p in (EXAMPLES / "vascular").glob("*.yaml")}, "steady set")
    for name, data in cases.items():
        example_matches(f"sv/steady/{name}.yaml", f"vascular/{name}.yaml")
        for key in ("eon_max_abs", "sv_max_abs"):
            require(0 <= number(data[key]) < 1e-5, name)
    for test in ("third_native", "third_archive", "native_archive"):
        for key, tol in dict(P=.5, V=.5, Q=6).items():
            limit = .0001 if test == "native_archive" else tol
            require(0 <= number(sv["waveform_max_rmse"][test][key]) <= limit, test)
    s = sv["eon_summaries"]
    require(s["third"]["cycles"] == 3 and s["periodic"]["converged"] and s["half_step"]["converged"], "sv cycles")
    av = s["periodic"]["AV_ml_per_beat"]
    require(abs(av-s["periodic"]["pulmonic_ml_per_beat"]) < .01 and
            abs(av-s["half_step"]["AV_ml_per_beat"]) < .01, "sv beat integral")
    for name, size, average, peak, flag in [
        ("physiome", 24, "mae_limit", "max_limit", "pass"),
        ("disease", 19, "limit_mean", "limit_max", "passed")
    ]:
        for r in table(name+"/metrics.csv", "variable", size):
            require(r[flag] == "1" and 0 <= number(r["mae"]) <= number(r[average]) and
                    0 <= number(r["max_error"]) <= number(r[peak]), r["variable"])
    valves = read("physiome/valves.json")
    require(valves["cycles"] == 36, "Shi cycle")
    for key in ("AV", "MV", "TV", "PValve"):
        require(abs(valves[key]["EON_mL"]-valves[key]["PMR_mL"]) <= .05, key)
    for r in table("disease/valves.csv", "variable", 4):
        diff = abs(number(r["eon_ml"])-number(r["pmr_ml"]))
        require(close(diff, r["abs_diff_ml"]) and diff <= .1, r["variable"])
    with (EXAMPLES / "mynard2012.csv").open(encoding="utf-8", newline="") as src:
        subset = list(csv.DictReader(src))
    all_samples = table("mynard2012/fig4.csv", "case pixel", 425)
    require(subset == [r for r in all_samples if r["case"] in {"normal", "mild"}] and len(subset) == 221,
            "Fig. 4 sample selection")
    area = {}
    for r in table("mynard2012/observed.csv", "case", 3):
        key = r["case"]
        scale = {"normal": 6.8, "mild": 3.4, "severe": 1.02}[key]
        require(0 <= number(r["max_solver_error_cm2"]) <= 1e-7, key)
        require(abs(number(r["mae_cm2"])/scale-number(r["mae_over_amax"])) < 1e-7, key)
        area[key] = number(r["mae_over_amax"]) <= .05
    require(area["normal"] and area["mild"], "released area windows")
    example_matches("mynard-diagnosis/fig67.csv", "mynard_pulmonary_mitral.csv")
    samples = table("mynard-diagnosis/fig67.csv", "case pixel", 707)
    trace = table("mynard-diagnosis/results/replay.csv", "case pixel", 707)
    for u,v in zip(samples,trace):
        require(u["case"] == v["case"] and u["pixel"] == v["pixel"] and
                close(u["dp_mmHg"],v["dp_mmHg"]) and close(u["area_cm2"],v["observed_cm2"]), u)
    for r in table("mynard-diagnosis/results/metrics.csv", "case", 4):
        key = r["case"]
        n, maximum = {"PV":(168,7.1), "PV_PH":(159,7.1), "MV":(189,7.7), "MV_MS":(191,2.31)}[key]
        data = [v for v in trace if v["case"] == key]
        require(len(data) == n and int(r["n"]) == n, key)
        loss = sum(abs(number(v["observed_cm2"])-number(v["eon128_cm2"])) for v in data)/(n*maximum)
        require(abs(loss-number(r["mae_over_amax"])) < 1e-7 and loss<=.05, key)
        require(all(0 <= number(v["eon128_cm2"]) <= maximum+1e-8 and
                    abs(number(v["eon128_cm2"])-number(v["eon64_cm2"])) <= 1e-4 for v in data), key)
    import subprocess
    import sys
    for key in ("open", "closed", "control", "eq15", "closed_control", "eq11"):
        example_matches("forward-expansion/"+key+".yaml", "bjordalsbakke/"+key+".yaml")
    frozen = ROOT/"forward-expansion"/"results"
    subprocess.run([sys.executable, str(frozen/"check.py"), str(frozen/"eon.csv")], check=True)
    print("Verified examples: 10 general YAML, Smith, Mynard Fig. 4 (two windows) and Figs. 6-7, 6 Bjordalsbakke cases")
    return area


def sinus():
    path = "sharma-sinus/"
    digitized = table(path+"fig2a.csv", "x", 58)
    samples = table(path+"measured.csv", "case phase_s", 116)
    summary = {r["case"]:r for r in table(path+"cross.csv","case",5)}
    extrema = table(path+"extrema.csv","case pair",25)
    numerical = table(path+"verified.csv","case",2)
    for r in numerical:
        key = r["case"]
        require(key in ("original","volume") and 0<=number(r["max_mmHg"])<=.05 and
                abs(number(r["Radau_closed_ms"])-number(r["EON_closed_ms"]))<=.1 and
                0<=number(r["balance_ml"])<1e-9 and 0<=number(r["drift_ml"])<1e-7,r)
        group = [s for s in samples if s["case"]==key]
        require(len(group)==58,key)
        deltas, local, valley, crest = [], [], [], []
        for source, sample in zip(digitized,group):
            t = (number(source["x"])-116.67)/494.26
            ref = (580.48-number(source["y"]))/3.2358
            error = number(sample["eon_mmHg"])-ref
            section = source["region"]
            require(section==sample["region"] and close(t,sample["phase_s"]) and
                    close(ref,sample["paper_mmHg"]) and close(error,sample["difference_mmHg"]),sample)
            if section!="overlap":
                deltas.append(error)
            if section in ("crest","trough"):
                local.append(error)
                (valley if section=="trough" else crest).append((t,ref))
        require(len(deltas)==57 and len(valley)==len(crest)==5,key)
        def rms(a):
            return math.sqrt(sum(v*v for v in a)/len(a))
        item = summary[key]
        require(close(rms(deltas),item["rmse"]) and close(rms(local),item["oscillation_rmse"]) and
                close(sum(deltas)/len(deltas),item["bias"]),item)
        events = sorted([e for e in extrema if e["case"]==key],key=lambda e:int(e["pair"]))
        require(len(events)==5,key)
        timing, swing = [], []
        for e,(t0,p0),(t1,p1) in zip(events,valley,crest):
            rise = number(e["peak_mmHg"])-number(e["valley_mmHg"])
            timing.extend([1000*(number(e["valley_s"])-t0),1000*(number(e["peak_s"])-t1)])
            swing.append(abs(rise-(p1-p0)))
            require(close(rise,e["rise_mmHg"]),e)
        period = 250*(number(events[-1]["valley_s"])-number(events[0]["valley_s"]))
        ref_period = 250*(valley[-1][0]-valley[0][0])
        worst = max(map(abs,timing))
        ok = rms(deltas)<=2 and worst<=3 and abs(period-ref_period)<=1 and max(swing)<=1
        require(close(period,item["period_ms"]) and close(worst,item["max_timing_ms"]) and
                close(sum(timing)/10,item["lag_ms"]) and close(max(swing),item["max_swing_error"]) and
                int(ok)==int(item["match"]),item)
        print("Sharma Psas",key,"RMSE",round(rms(deltas),4),"mmHg, timing",round(worst,3),"ms, within screen",ok)
    for e in table(path+"matrix.csv","case",5):
        require(0<=number(e["Psas"])<.001 and 0<=number(e["display_max_mmHg"])<.05,e)
    require(summary["volume"]["match"]=="1","Sharma fitted control")
    # A match on the adjusted case can never clear a failure on the published inputs.
    return summary["original"]["match"]=="1"


def comparisons():
    ks = table("ks2006b/targets.csv", "case metric", 19)
    for r in ks:
        diff = abs(number(r["computed"])-number(r["paper"]))
        require(close(diff, r["abs_diff"]) and (diff <= number(r["limit"])) == bool(int(r["passed"])), r)
    print("KS 2006b:", sum(int(r["passed"]) for r in ks), "/ 19")
    for r in table("ks2006b/metrics.csv", "variant case", 18):
        require(0 <= number(r["drift_ml"]) < 1e-7, r["variant"])
    groups = {False: [], True: []}
    for r in table("arteries/summary.csv", "case metric", 72):
        diff = number(r["EON"])-number(r["target"])
        ok = abs(diff) <= number(r["limit"])
        require(close(diff, r["delta"]) and str(ok) == r["in_range"], r)
        require(abs(number(r["EON"])-number(r["DOP853"])) <= .04, r)
        groups[r["case"].startswith("source_")].append(ok)
    for source, passed in groups.items():
        require(len(passed) == 36, "R6 case count")
        print("Varanis R6", "1988" if source else "2026", sum(passed), "/ 36")
    for r in table("arteries/numeric.csv", "case", 12):
        for k, v in r.items():
            if k != "case":
                require(0 <= number(v) < (1e-7 if k == "drift_mL" else .8 if k.startswith("Q") else .1), k)
    af = table("af/comparison.csv", "mode metric", 111)
    published = {r["metric"]: r for r in table("af/table2.csv", "metric", 37)}
    for r in af:
        for k in ("mean", "sd"):
            target = number(published[r["metric"]][r["mode"]+"_"+k])
            require(close(target, r["paper_"+k]) and close(100*(number(r[k])-target)/target, r[k+"_pct"]), r)
    for rows in (af, [r for r in af if r["primary"] == "1"]):
        print("AF mean, SD, total:", sum(abs(number(r["mean_pct"])) <= 5 for r in rows),
              sum(abs(number(r["sd_pct"])) <= 20 for r in rows), len(rows))
    for r in table("af/holdout.csv", "seed mode key", 18):
        require(r["seed"] in ("75001","75002") and r["key"] in ("SV","EF","CO"), r)
        for stat, tol in [("mean",.05), ("sd",.20)]:
            target = number(published[r["key"]][r["mode"]+"_"+stat])
            require(close(target, r["paper_"+stat]) and abs(number(r[stat])/target-1)<=tol
                    and r[stat+"_ok"]=="1", r)
    for r in table("af/flux.csv", "seed mode", 6):
        require(int(r["n"])==5000 and 0<=number(r["max_balance_ml"])<1e-8
                and 0<=number(r["max_drift_ml"])<1e-6, r)
    print("AF secondary filling statistics only: 18/18 means and 18/18 SDs, 30000 beats")
    for r in table("ks-diagnosis/metrics.csv", "variant case", 38):
        require(0<=number(r["drift_ml"])<1e-7, r["variant"])
    for r in table("liang-diagnosis/summary.csv","case phase",9):
        require(0<=number(r["algebra_max"])<1e-8, r["case"])
    for r in table("varanis-diagnosis/metrics.csv","R6_source case",16):
        require(all(0<=number(r[k])<1e-7 for k in ("mass_err","LV_err","AO_err")), r["case"])
        net = number(r["forward"])-number(r["reverse"])
        hr = 100 if r["case"]=="rate" else 75
        require(close(net,r["net"]) and close(net*hr/1000,r["net_CO"])
                and 0<=number(r["max_step_diff"])<.01,r["case"])
    for r in table("ventricles/force.csv","window",3):
        require(abs(number(r["recovered_dp_mmHg"])-number(r["actual_dp_mmHg"]))<.5,r["window"])
    import runpy
    runpy.run_path(str(ROOT/"ventricles"/"units.py"))["check"]()
    for r in table("ventricles/sharma.csv","scenario",7):
        count = sum(lo<=number(r[k])<=hi for k,lo,hi in [
            ("LV_peak",115,120), ("AV_net",51.7,85.7), ("PP_AO",33.2,52.4)])
        count += sum(0<=number(r[k+"_nrmse"])<=10 for k in ("P","V","Q","PV"))
        require(count==int(r["passed"]),r["scenario"])
    for r in table("tonini-diagnosis/distance.csv", "case steps", 6):
        require(r["steps"] in ("3000","6000") and r["case"] in ("baseline","add_PV","remove_PV"), r)
        require(0<=number(r["drift_ml"])<1e-7 and round(number(r["LV_SV"]),1)==64.1, r)
        require(0<number(r["distance25"])<number(r["distance2"]),r)
    for r in table("tonini-diagnosis/transient.csv", "samples", 6):
        require(close(number(r["samples"])*number(r["h_us"]),750000) and
                0 < number(r["state_only"]) < number(r["full_eq24"]), r)
    print("Tonini: 3 allocations x 2 time grids, same rounded LV stroke volume")
    direct = [r for r in table("inverse/comparison.csv", "key", 31) if r["scope"] == "comparison"]
    require(len(direct) == 18, "Tonini independent quantities")
    print("Tonini max absolute %", max(abs(number(r["error_pct"])) for r in direct))
    circ = read("circadapt/summary.json")["EON"]
    print("EON-only multistart within 0.1:", circ["mean_within_0.1"], "/", circ["attempted"])
    healthy = sinus()
    original = followups()
    return healthy and original and all(groups[False]) and all(int(r["passed"]) for r in ks) and all(
        abs(number(r["mean_pct"])) <= 5 and abs(number(r["sd_pct"])) <= 20 for r in af)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--strict", action="store_true", help="also require every KS, AF, printed R6 and Fig. 4 target plus the baseline Sharma sinus, mitral and original VAL screens")
    p.add_argument("--val-csv", action="store_true",
                   help="check original VAL only and write scalar sensitivity CSV to stdout")
    args = p.parse_args()
    if args.val_csv:
        if args.strict:
            p.error("--strict requires the full audit and cannot be combined with --val-csv")
        _, changes = val_replay(ROOT.parent/"val/evidence")
        writer = csv.DictWriter(sys.stdout, fieldnames=list(changes[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(changes)
        raise SystemExit(0)
    areas = verified()
    print("Mynard area:", areas)
    matched = comparisons()
    if args.strict and not (matched and all(areas.values())):
        print("Unresolved paper discrepancies. See validation/replay/README.md")
        raise SystemExit(2)
