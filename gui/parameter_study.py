"""Bounded native 0D–1D local sensitivity and EONOpt calibration.

Only graph numeric fields and native observation channels are configurable.
No user-supplied executable, path, optimizer code or shell command is accepted.
"""
import bisect
import copy
import csv
import hashlib
import importlib.util
import json
import math
from pathlib import Path

PARAMETERS = {
    "R": ("R",), "RL": ("R", "L"), "Valve": ("R",),
    "C": ("C",), "Chamber": ("Ep", "Ea"),
    "RCR": ("Rp", "Rd", "C"),
    "Vessel1D": ("E", "R0", "h0"),
    "TaperedVessel1D": ("E", "Rp", "Rd", "h0"),
    "Vein1D": ("E", "R0", "h0"),
}
KINDS = {"pressure_pa", "flow_m3_s", "volume_m3", "area_m2",
         "interface_pressure_pa", "interface_inward_flow_m3_s"}

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def number(x):
    require(type(x) in (int, float) and math.isfinite(x), "Expected finite numeric value")
    return float(x)

def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for data in iter(lambda: f.read(1024*1024), b""):
            h.update(data)
    return h.hexdigest()

def csv_rows(path):
    require(path.is_file() and path.stat().st_size <= 64*1024*1024, "Missing/oversized native CSV")
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames), "Bad native CSV header")
        for row in reader:
            require(None not in row and None not in row.values(), "Bad native CSV row")
            yield row

def channel_key(c):
    return tuple(c[k] for k in ("source", "domain", "object", "cell", "quantity", "channel"))

def checked_channel(c, periodic):
    require(isinstance(c, dict) and set(c) == {"source","domain","object","cell","quantity","channel"}, "Invalid observation channel")
    require(all(isinstance(v, str) and len(v) <= 256 for v in c.values()), "Invalid channel identifier")
    src, domain, obj, cell, q, native = channel_key(c)
    require(q in KINDS and obj, "Unsupported quantity")
    if periodic:
        require(src == "periodic" and native, "Expected native periodic channel")
    else:
        require(native == "" and ((src == "field" and domain.isdecimal() and cell.isdecimal()
                    and q in {"pressure_pa","flow_m3_s","area_m2"})
                or (src == "lumped" and domain.isdecimal() and cell == ""
                    and q in {"pressure_pa","flow_m3_s","volume_m3"})
                or (src == "interface" and domain == cell == "" and q == "interface_pressure_pa")),
                "Invalid transient channel")
    return dict(c)

def observations(root, series, periodic):
    """Return requested native values with bounded linear interpolation, never extrapolate."""
    out = []
    if periodic:
        meta = json.loads((root/"periodic.json").read_text(encoding="utf-8"))
        require(meta.get("converged") is True, "Periodic study requires converged native result")
        kinds = {r["channel"]:r["kind"] for r in csv_rows(root/"periodic_channels.csv")}
        labels = {r["channel"]:r for r in csv_rows(root/"periodic_labels.csv")}
        rows = list(csv_rows(root/"periodic_last.csv"))
    for s in series:
        c = s["channel"]
        src, domain, obj, cell, q, native = channel_key(c)
        if periodic:
            label = labels.get(native, {})
            require(kinds.get(native)==q and all(label.get(k)==v for k,v in
                    (("domain",domain),("object",obj),("cell",cell))), "Native periodic channel identity changed")
            raw = ((r["phase_s"],r[native]) for r in rows)
        elif src == "field":
            raw = ((r["time_s"],r[q]) for r in csv_rows(root/"fields.csv")
                   if (r["domain"],r["vessel"],r["cell"]) == (domain,obj,cell))
        elif src == "lumped":
            raw = ((r["time_s"],r["value_si"]) for r in csv_rows(root/"lumped.csv")
                   if (r["domain"],r["name"],r["quantity"]) == (domain,obj,q))
        else:
            raw = ((r["time_s"],r["pressure_pa"]) for r in csv_rows(root/"interfaces.csv") if r["junction"]==obj)
        points = [(number(float(t)),number(float(v))) for t,v in raw]
        require(len(points)>=2 and all(b[0]>a[0] for a,b in zip(points,points[1:])), "Missing/nonmonotonic native channel")
        times = [p[0] for p in points]
        for sample in s["samples"]:
            t = sample[0]
            require(times[0]<=t<=times[-1], "Observation outside native time range")
            j = bisect.bisect_left(times,t)
            if j<len(times) and times[j]==t:
                out.append(points[j][1])
            else:
                a,x = points[j-1]; b,y = points[j]
                w=(t-a)/(b-a)
                out.append(number((1-w)*x+w*y))
    return out

def prepare(graph, study, source_root, periodic):
    require(isinstance(study,dict) and set(study)=={"mode","parameters","series","budget","fd_step","iterations"}, "Invalid study request")
    mode=study["mode"]
    require(mode in ("sensitivity","inverse"), "Invalid study mode")
    budget, iterations=study["budget"],study["iterations"]
    require(type(budget) is int and 3<=budget<=48 and type(iterations) is int and 1<=iterations<=12, "Evaluation/iteration limit")
    step=number(study["fd_step"]); require(1e-5<=step<=.1, "FD step outside [1e-5,0.1]")
    nodes={n["id"]:n for n in graph["nodes"]}
    require(isinstance(study["parameters"],list) and 1<=len(study["parameters"])<=4, "Select 1–4 parameters")
    params=[];seen=set()
    for p in study["parameters"]:
        require(isinstance(p,dict) and set(p)=={"node","key","lower","upper"} and
                isinstance(p["node"],str) and isinstance(p["key"],str), "Invalid parameter")
        n=nodes.get(p["node"],{}); key=p["key"]
        require(key in PARAMETERS.get(n.get("type"),()) and (p["node"],key) not in seen, "Unsupported or duplicate parameter")
        require(isinstance(n.get("params"),dict) and key in n["params"],"Selected parameter absent from source graph")
        x=number(n["params"][key]);lo=number(p["lower"]);hi=number(p["upper"])
        require(0<lo<=x<=hi and lo<hi and math.isfinite(hi-lo), "Bounds must be positive and contain baseline")
        seen.add((p["node"],key));params.append({**p,"lower":lo,"upper":hi,"initial":x})
    require(isinstance(study["series"],list) and 1<=len(study["series"])<=4, "Select 1–4 observation channels")
    series=[];count=0;seen=set()
    for s in study["series"]:
        require(isinstance(s,dict) and set(s)=={"channel","samples"} and isinstance(s["samples"],list)
                and 2<=len(s["samples"])<=256,"Invalid observation series")
        c=checked_channel(s["channel"],periodic);k=channel_key(c)
        require(k not in seen,"Duplicate observation channel");seen.add(k)
        samples=[]
        for p in s["samples"]:
            require(isinstance(p,list) and len(p)==(3 if mode=="inverse" else 1),"Invalid observation row")
            row=[number(x) for x in p]
            require(not samples or row[0]>samples[-1][0],"Observation time must increase")
            require(mode!="inverse" or row[2]>0,"Observation sigma must be positive")
            samples.append(row)
        count+=len(samples);series.append({"channel":c,"samples":samples})
    require(count<=256 and (mode!="inverse" or count>=len(params)), "Invalid total observation count")
    baseline=observations(source_root,series,periodic)
    scales=[];targets=[];i=0
    for s in series:
        n=len(s["samples"]);values=baseline[i:i+n];i+=n
        if mode=="inverse":
            targets.extend(p[1] for p in s["samples"]);scales.extend(p[2] for p in s["samples"])
        else:
            scale=max(abs(x) for x in values)
            require(scale>0,"Sensitivity normalization undefined for all-zero baseline channel")
            scales.extend([scale]*n)
    return {"mode":mode,"parameters":params,"series":series,"budget":budget,
            "fd_step":step,"iterations":iterations,"baseline":baseline,"scales":scales,"targets":targets}

def changed_graph(graph, params, values):
    result=copy.deepcopy(graph);nodes={n["id"]:n for n in result["nodes"]}
    for p,x in zip(params,values):
        require(p["lower"]<=number(x)<=p["upper"],"Candidate outside bounds")
        nodes[p["node"]]["params"][p["key"]]=x
    return result

def optimizer(path):
    require(path and path.is_file(),"Configure EON_OPT_CALIBRATION to trusted EONOpt/tools/calibration.py")
    spec=importlib.util.spec_from_file_location("_eonopt_calibration",path)
    require(spec and spec.loader,"Cannot load EONOpt calibration")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    require(callable(getattr(mod,"calibrate",None)),"EONOpt calibrate unavailable")
    return mod.calibrate

def local_rank(columns, relative=1e-8):
    """Pivoted, twice reorthogonalized small-column QR; diagnostic, not SVD."""
    vectors=[list(c["normalized"]) for c in columns]
    require(vectors and all(len(v)==len(vectors[0]) for v in vectors),"Invalid sensitivity matrix")
    norms=[math.hypot(*v) for v in vectors]
    largest=max(norms)
    if largest==0:
        return {"rank":0,"parameters":len(vectors),"relative_threshold":relative,
                "method":"pivoted modified Gram-Schmidt (twice reorthogonalized)",
                "column_cosines":[[None]*len(vectors) for _ in vectors]}
    # Scale before inner products to avoid overflow. Zero columns have undefined cosine.
    unit=[[a/n for a in v] if n else None for v,n in zip(vectors,norms)]
    cos=[[max(-1.,min(1.,math.fsum(a*b for a,b in zip(u,v)))) if u is not None and v is not None else None
          for v in unit] for u in unit]
    remaining=[[a/largest for a in v] for v in vectors]
    basis=[]
    while remaining:
        pivot=max(range(len(remaining)),key=lambda j:math.hypot(*remaining[j]))
        v=remaining.pop(pivot)
        size=math.hypot(*v)
        if size<=relative:break
        q=[a/size for a in v];basis.append(q)
        for j,w in enumerate(remaining):
            for _ in range(2):
                a=math.fsum(u*z for u,z in zip(q,w))
                w=[u-a*z for u,z in zip(w,q)]
            remaining[j]=w
    return {"rank":len(basis),"parameters":len(vectors),"relative_threshold":relative,
            "method":"pivoted modified Gram-Schmidt (twice reorthogonalized)","column_cosines":cos}

def run_study(graph, problem, forward, calibrate=None, cancel=lambda:None):
    """Forward returns real native observations. Reuse source baseline and exact candidates."""
    p=problem["parameters"];x0=[v["initial"] for v in p]
    lo=[v["lower"] for v in p];hi=[v["upper"] for v in p];scale=problem["scales"]
    n=len(scale);cache={tuple(x0):problem["baseline"]};records=[]
    limit=problem["budget"]+2*len(p) if problem["mode"]=="inverse" else 2*len(p)
    def evaluate(x):
        cancel();key=tuple(x)
        if key not in cache:
            require(len(records)<limit,"Native evaluation budget exceeded")
            y=[number(v) for v in forward(changed_graph(graph,p,x))]
            require(len(y)==n,"Native response shape changed")
            cache[key]=y;records.append({"parameters":list(x),"values_si":y})
        return cache[key]
    def residual(x):
        return [number((a-b)/s) for a,b,s in zip(evaluate(x),problem["targets"],scale)]
    initial=problem["baseline"];x=x0;result=None
    if problem["mode"]=="inverse":
        require(calibrate is not None,"EONOpt calibration is required")
        result=calibrate(residual,x0,lo,hi,budget=problem["budget"],step=problem["fd_step"],
                         tolerance=1e-7,max_iterations=problem["iterations"],min_unit_step=0.)
        x=list(result["parameters"])
    final=evaluate(x);columns=[]
    for j,v in enumerate(p):
        a=list(x);b=list(x);h=problem["fd_step"]*(hi[j]-lo[j])
        a[j]=max(lo[j],x[j]-h);b[j]=min(hi[j],x[j]+h)
        require(b[j]>a[j],"Unrepresentable FD interval")
        ya=evaluate(a);yb=evaluate(b)
        physical=[number((u-w)/(b[j]-a[j])) for u,w in zip(yb,ya)]
        normalized=[number(d*(hi[j]-lo[j])/s) for d,s in zip(physical,scale)]
        columns.append({"parameter":v["node"]+"."+v["key"],"minus":a[j],"plus":b[j],
                        "physical":physical,"normalized":normalized,
                        "rms_normalized":math.hypot(*normalized)/math.sqrt(n)})
    report={"schema":1,"mode":problem["mode"],"parameters":p,"series":problem["series"],
            "scales_si":scale,"initial_values_si":initial,"final_values_si":final,
            "initial_parameters":x0,"final_parameters":x,"calibration":result,
            "sensitivity_columns":columns,"sensitivity_at":"final" if result else "baseline",
            "method":"bounded full native trajectory finite differences; normalized by parameter range and observation scale",
            "normalization":"measurement sigma" if result else "maximum absolute baseline value per channel",
            "native_evaluations":len(records),"native_evaluation_limit":limit,
            "baseline_reused":True,"evaluations":records,"scope":"local model study; not clinical validation, no posterior or holdout claim"}
    if result:
        report["objective_initial"]=number(.5*math.fsum(((a-b)/s)**2 for a,b,s in zip(initial,problem["targets"],scale)))
        report["objective_final"]=number(.5*math.fsum(((a-b)/s)**2 for a,b,s in zip(final,problem["targets"],scale)))
    require(all(math.isfinite(c["rms_normalized"]) for c in columns),"Nonfinite sensitivity norm")
    report["local_rank"]=local_rank(columns)
    for c in columns:
        i=0;c["channel_rms"]=[]
        for s in problem["series"]:
            k=len(s["samples"]);values=c["normalized"][i:i+k];i+=k
            c["channel_rms"].append(math.hypot(*values)/math.sqrt(k))
    return report,changed_graph(graph,p,x)
