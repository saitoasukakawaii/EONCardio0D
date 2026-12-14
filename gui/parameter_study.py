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
MAX_PARAMETERS=8
MAX_CHANNELS=8
MAX_OBSERVATIONS=512
MAX_DESIGN_ROWS=192
GLOBAL_MODES={"morris","sobol"}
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

def parameter_container(node, key, vessel=None):
    """Resolve only explicit, supported physical values by stable imported label."""
    params=node.get("params")
    require(isinstance(params,dict),"Parameter container missing")
    if vessel is None:
        require(key in PARAMETERS.get(node.get("type"),()),"Unsupported module parameter")
        target=params
    else:
        require(node.get("type")=="Network1D" and isinstance(vessel,str) and 0<len(vessel)<=64,"Invalid imported vessel selector")
        config=params.get("config")
        require(isinstance(config,dict) and isinstance(config.get("network"),list),"Invalid imported network")
        matches=[v for v in config["network"] if isinstance(v,dict) and v.get("label")==vessel]
        require(len(matches)==1,"Imported vessel label missing or ambiguous")
        target=matches[0]
        kind="Vein1D" if target.get("vesselType")=="vein" else "TaperedVessel1D" if ("Rp" in target or "Rd" in target) else "Vessel1D"
        require(key in PARAMETERS[kind],"Unsupported imported vessel parameter")
    require(key in target,"Selected parameter absent from source graph")
    require(number(target[key])>0,"Parameter must be positive")
    return target

def parameter_name(p):
    return p["node"]+("/"+p["vessel"] if "vessel" in p else "")+"."+p["key"]

def design_options(study, d):
    mode=study["mode"]
    design=study.get("design")
    require(isinstance(design,dict) and set(design)=={"samples","seed","levels"},"Invalid global design options")
    n,seed,levels=(design[k] for k in ("samples","seed","levels"))
    require(type(n) is int and (2 if mode=="morris" else 4)<=n<=64,"Invalid design sample count")
    require(type(seed) is int and 0<=seed<=2**32-1,"Invalid random seed")
    require(type(levels) is int and 4<=levels<=16 and levels%2==0,"Invalid Morris levels")
    count=n*(d+(1 if mode=="morris" else 2))
    require(count<=min(study["budget"],MAX_DESIGN_ROWS),"Design exceeds native evaluation budget")
    return {**design,"rows":count}

def prepare(graph, study, source_root, periodic):
    require(isinstance(study,dict),"Invalid study request")
    mode=study.get("mode")
    require(isinstance(mode,str) and mode in {"sensitivity","inverse"}|GLOBAL_MODES,"Invalid study mode")
    fields={"mode","parameters","series","budget","fd_step","iterations"}
    require(set(study)==fields|({"design"} if mode in GLOBAL_MODES else set()),"Invalid study request")
    budget, iterations=study["budget"],study["iterations"]
    require(type(budget) is int and 3<=budget<=(MAX_DESIGN_ROWS if mode in GLOBAL_MODES else 96) and type(iterations) is int and 1<=iterations<=24, "Evaluation/iteration limit")
    step=number(study["fd_step"]); require(1e-5<=step<=.1, "FD step outside [1e-5,0.1]")
    nodes={n["id"]:n for n in graph["nodes"]}
    require(isinstance(study["parameters"],list) and 1<=len(study["parameters"])<=MAX_PARAMETERS, "Select 1–8 parameters")
    params=[];seen=set()
    for p in study["parameters"]:
        require(isinstance(p,dict) and set(p) in ({"node","key","lower","upper"},{"node","key","lower","upper","vessel"}) and
                isinstance(p["node"],str) and isinstance(p["key"],str) and ("vessel" not in p or isinstance(p["vessel"],str)), "Invalid parameter")
        n=nodes.get(p["node"],{});key=p["key"];vessel=p.get("vessel")
        ident=(p["node"],vessel,key)
        require(ident not in seen,"Duplicate parameter")
        container=parameter_container(n,key,vessel)
        x=number(container[key]);lo=number(p["lower"]);hi=number(p["upper"])
        require(0<lo<=x<=hi and lo<hi and math.isfinite(hi-lo), "Bounds must be positive and contain baseline")
        seen.add(ident);params.append({**p,"lower":lo,"upper":hi,"initial":x})
    design=design_options(study,len(params)) if mode in GLOBAL_MODES else None
    require(isinstance(study["series"],list) and 1<=len(study["series"])<=MAX_CHANNELS, "Select 1–8 observation channels")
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
    require(count<=MAX_OBSERVATIONS and (mode!="inverse" or count>=len(params)), "Invalid total observation count")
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
            "fd_step":step,"iterations":iterations,"baseline":baseline,"scales":scales,"targets":targets,"design":design}

def changed_graph(graph, params, values):
    result=copy.deepcopy(graph);nodes={n["id"]:n for n in result["nodes"]}
    require(len(params)==len(values),"Candidate dimension mismatch")
    for p,x in zip(params,values):
        require(p["lower"]<=number(x)<=p["upper"],"Candidate outside bounds")
        parameter_container(nodes[p["node"]],p["key"],p.get("vessel"))[p["key"]]=x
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
    require(problem["mode"] in ("sensitivity","inverse"),"Expected local study")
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
        columns.append({"parameter":parameter_name(v),"minus":a[j],"plus":b[j],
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

def channel_means(values, problem):
    """Trapezoidal time mean in SI, divided by baseline peak magnitude."""
    result=[];i=0
    require(len(values)==len(problem["scales"]),"Response shape changed")
    for s in problem["series"]:
        times=[p[0] for p in s["samples"]];k=len(times)
        span=times[-1]-times[0]
        require(math.isfinite(span) and span>0,"Invalid observation span")
        scale=problem["scales"][i]
        y=[number(v/scale) for v in values[i:i+k]]
        result.append(number(math.fsum(((b-a)/span)*(.5*u+.5*v)
                      for a,b,u,v in zip(times,times[1:],y,y[1:]))))
        i+=k
    return result

def run_global(graph,problem,forward,design_cli,cancel=lambda:None):
    """EONOpt CLI supplies the design and computes statistics; native solver supplies every row."""
    mode=problem["mode"];require(mode in GLOBAL_MODES,"Invalid global mode")
    p=problem["parameters"];cfg=problem["design"];d=len(p);expected=cfg["rows"]
    # Safe internal parameter IDs, never executable or user-provided path tokens.
    space="".join("p"+str(i)+" "+repr(v["lower"])+" "+repr(v["upper"])+" linear\n" for i,v in enumerate(p))
    args=[str(cfg["samples"]),str(cfg["seed"])]
    if mode=="morris":args.append(str(cfg["levels"]))
    points=design_cli(mode+"-design",space,args)
    require(isinstance(points,list) and len(points)==expected,"EONOpt design row count mismatch")
    checked=[]
    for row in points:
        require(isinstance(row,list) and len(row)==d,"EONOpt design dimension mismatch")
        x=[number(v) for v in row]
        require(all(v["lower"]<=a<=v["upper"] for v,a in zip(p,x)),"EONOpt design outside bounds")
        checked.append(x)
    x0=[v["initial"] for v in p];base=problem["baseline"];n=len(base)
    cache={tuple(x0):base};records=[];scalar_rows=[]
    for x in checked:
        cancel();key=tuple(x)
        if key not in cache:
            require(len(records)<expected,"Native budget exceeded")
            y=[number(v) for v in forward(changed_graph(graph,p,x))]
            require(len(y)==n,"Native response shape changed")
            cache[key]=y;records.append({"parameters":x,"values_si":y})
        scalar_rows.append(channel_means(cache[key],problem))
    statistics=[]
    keys=("mean","mean_absolute","standard_deviation") if mode=="morris" else ("first","total")
    for i,s in enumerate(problem["series"]):
        cancel();values=[r[i] for r in scalar_rows]
        if mode=="sobol" and all(v==values[0] for v in values):
            stats={"status":"undefined_zero_variance","first":[None]*d,"total":[None]*d,"variance":0.}
        else:
            stats=design_cli(mode+"-index",space,args,values)
            require(isinstance(stats,dict) and set(stats)==set(keys)|({"variance"} if mode=="sobol" else set()),"Invalid EONOpt statistic layout")
            for k in keys:
                require(isinstance(stats[k],list) and len(stats[k])==d,"Invalid EONOpt statistic dimension")
                stats[k]=[number(v) for v in stats[k]]
            if mode=="sobol":
                stats["variance"]=number(stats["variance"]);require(stats["variance"]>0,"Invalid Sobol variance")
            else:
                require(all(v>=0 for k in ("mean_absolute","standard_deviation") for v in stats[k]),"Invalid Morris statistic")
            stats["status"]="computed"
        statistics.append({"channel":s["channel"],**stats})
    report={"schema":1,"mode":mode,"parameters":p,"series":problem["series"],"design":cfg,
            "parameter_names":[parameter_name(v) for v in p],"initial_parameters":x0,
            "initial_values_si":base,"scales_si":problem["scales"],
            "scalar_functional":"trapezoidal time mean of each SI channel divided by its baseline peak magnitude",
            "distribution":"independent uniform physical parameters within declared bounds",
            "method":"EONOpt native Morris elementary effects" if mode=="morris" else "EONOpt native Sobol/Jansen first and total effects",
            "statistics":statistics,"design_points":checked,"design_scalar_responses":scalar_rows,
            "native_evaluations":len(records),"native_evaluation_limit":expected,
            "design_rows":expected,"cached_rows":expected-len(records),"evaluations":records,
            "baseline_reused":tuple(x0) in {tuple(x) for x in checked},
            "scope":"bounded exploratory global sensitivity; finite sample estimates, no convergence or clinical claim"}
    return report,None
