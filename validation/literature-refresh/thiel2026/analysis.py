"""Summarize the frozen grid, measured raster and counterfactual checks."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from math import sqrt
from pathlib import Path
from statistics import mean, median

from thiel_model import CENTRE, HERE, GRID

DATA = HERE/"data"
TEXT = {"variable","flag","node","status","solver","source"}
VARIABLES = ("map","co")


def rows(name, root=DATA):
    with (root/(name+".csv")).open(encoding="utf-8",newline="") as file:
        return [{k:(v if k in TEXT else float(v)) for k,v in row.items() if v != ""}
                for row in csv.DictReader(file)]


def key(row):
    return tuple(row[k] for k in ("e","r","dv"))


def unique(data):
    result = {key(row):row for row in data}
    if len(result) != len(data):
        raise ValueError("Duplicate conditions")
    return result


def measured(figure):
    pooled = defaultdict(lambda:defaultdict(list))
    for row in figure:
        if row["flag"] == "read":
            pooled[key(row)][row["variable"]].append(row["value"])
    return {k:{var:mean(v) for var,v in d.items()} for k,d in pooled.items()}


def region(row):
    return 58.5 <= row["map"] <= 71.5 and 2.7 <= row["co"] <= 3.3


def errors(values):
    if not values:
        return {"n":0}
    return dict(n=len(values),bias=mean(values),mae=mean(map(abs,values)),
                rms=sqrt(mean(x*x for x in values)),max_abs=max(map(abs,values)),
                low=min(values),high=max(values))


def compare(simulated,reference,allowed=None):
    keys = sorted(k for k,row in simulated.items() if row["status"]=="settled" and k in reference
                  and (allowed is None or k in allowed))
    out = {}
    for var in VARIABLES:
        pairs = [(simulated[k][var],reference[k][var]) for k in keys if var in reference[k]]
        out[var] = errors([x-y for x,y in pairs])
        out[var]["within_10pct"] = sum(abs(x-y) <= .1*y for x,y in pairs)
    common = [k for k in keys if all(v in reference[k] for v in VARIABLES)]
    out["joint_region"] = dict(eligible=len(common),simulated=sum(region(simulated[k]) for k in common),
                               measured=sum(region(reference[k]) for k in common),
                               both=sum(region(simulated[k]) and region(reference[k]) for k in common))
    return out


def bound(m,co,r):
    """Equation A9/A11 mean drops, then A2–A7 and mean atrial pressure."""
    q = co/.06
    svn = m-(.053+r)*q
    systemic = .08*m+.9*(m-.003*q)+20.5*svn
    pulmonary = (20.5*.006+3.8*.066+.18*.068)*q
    ra = max(0.,svn-.01*q)/.225
    return systemic,systemic+pulmonary+ra


def volume_checks(measurements,dm=0.,dq=0.):
    values = []
    for (e,r,dv),row in sorted(measurements.items()):
        if not all(v in row for v in VARIABLES):
            continue
        b1,b2 = bound(row["map"]-dm,row["co"]+dq,r)
        values.append(dict(e=e,r=r,dv=dv,systemic=b1,lower=b2,
                           minimum_start=b2-dv,margin=550+dv-b2))
    return values


def volume_summary(measurements,dm,dq):
    v = volume_checks(measurements,dm,dq)
    largest = max(v,key=lambda row:row["minimum_start"])
    return dict(n=len(v),delta_map=-dm,delta_co=dq,
                systemic=sum(x["systemic"]>550+x["dv"] for x in v),
                full=sum(x["margin"]<0 for x in v),largest=largest)


def raster_summary(figure,contours):
    result = {}
    for var in VARIABLES:
        group = [x for x in figure if x["variable"]==var]
        pools = defaultdict(list)
        for row in group:
            if row["flag"]=="read":
                pools[key(row)].append(row["value"])
        ranges = [max(v)-min(v) for v in pools.values() if len(v)>1]
        cross = [x for x in contours if x["variable"]==var]
        result[var] = dict(flags=dict(Counter(x["flag"] for x in group)),
                           duplicate_triples=len(ranges),max_span=max(ranges),mean_span=mean(ranges),
                           median_rms=median(x["rms"] for x in group),
                           max_radius_change=max(abs(x["radius_change"]) for x in group),
                           max_one_px=max(x["one_px"] for x in group),
                           contour=errors([x["value"]-x["contour"] for x in cross]),
                           solid=errors([x["value"]-x["contour"] for x in cross if x["contour"] in (65,3)]))
    return result


def refinement(data):
    coarse = unique([row for row in data if row["step_us"]==100])
    fine = unique([row for row in data if row["step_us"]==50])
    if sorted(coarse) != sorted(fine):
        raise ValueError("Unpaired refinement cases")
    pairs = [(a,fine[k]) for k,a in coarse.items()]
    settled = [(a,b) for a,b in pairs if a["status"]==b["status"]=="settled"]
    failed = [(a,b) for a,b in pairs if a["status"]==b["status"]=="volume_domain"]
    return dict(total=len(pairs),settled=len(settled),failed=len(failed),
                max_stop_difference_s=max((abs(a["stop_s"]-b["stop_s"]) for a,b in failed),default=None),
                **{var:max(abs(a[var]-b[var]) for a,b in settled) for var in (*VARIABLES,"pp")})


def numerics(data):
    valid = [r for r in data if r["status"]!="volume_domain"]
    return dict(counts=dict(Counter(r["status"] for r in data)),
                nodes=dict(Counter(r["node"] for r in data if "node" in r)),
                dose=max(abs(r["dv"]-r["dose_ml"]) for r in valid),
                residual=max(r["max_residual_ml"] for r in valid),
                max_beat_delta={v:max(abs(r[p+v+"_change"]) for p in ("","pre_") for r in valid)
                                for v in VARIABLES},
                max_av_series_gap=max(abs(r["co"]-r["sart_co"]) for r in valid))


def summary(root=DATA):
    def load(name):
        return rows(name,root)
    fig = load("figure3")
    ref = measured(fig)
    rate = load("rate")
    raw = dict(primary=load("primary"),adjusted=load("adjusted"),
               hr60=[r for r in rate if r["hr"]==60],hr85=[r for r in rate if r["hr"]==85])
    data = {name:unique(v) for name,v in raw.items()}
    base,fit = data["primary"],data["adjusted"]
    matched = {k for k in GRID if k!=CENTRE and base[k]["status"]==fit[k]["status"]=="settled"}
    inventory = [volume_summary(ref,dm,dq) for dm,dq in ((0,0),(3,.15),(3,.30))]
    origin,slow = load("origin"),load("slow")
    results = dict(raster=raster_summary(fig,load("contours")),
                   figure_joint_region=sum(map(region,ref.values())),
                   centre=dict(figure=ref[CENTRE],primary=base[CENTRE],adjusted=fit[CENTRE]),
                   inventory=inventory,matched_n=len(matched),
                   matched={s:compare(data[s],ref,matched) for s in ("primary","adjusted")},
                   refinement={s:refinement(load(s)) for s in ("refine","adjusted_refine")},
                   origin=numerics(origin),slow=numerics(slow),
                   timing=load("timing"))
    for name,group in data.items():
        eligible = set(GRID)-{CENTRE} if name=="adjusted" else set(GRID)
        results[name] = dict(numerics=numerics(list(group.values())),vs_figure=compare(group,ref,eligible),
                             panels=[compare(group,measured([r for r in fig if r["panel"]==i]),eligible)
                                     for i in (1,2,3)])
    def delta(a,b):
        common = [k for k in sorted(a.keys()&b.keys()) if a[k]["status"]==b[k]["status"]=="settled"]
        return dict(n=len(common),**{v:max(abs(a[k][v]-b[k][v]) for k in common) for v in VARIABLES})
    results["translation_vs_primary"] = delta(unique(origin),base)
    results["slow_vs_translation"] = delta(unique(slow),unique(origin))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=DATA)
    print(json.dumps(summary(parser.parse_args().data),indent=2,ensure_ascii=False,allow_nan=False))
