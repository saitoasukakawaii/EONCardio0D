"""Optional absolute-time GUI bridge to eon-transient. No native solver changes."""
import csv
import io
import json
import math
import os
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

# Isolated portable Python (-I) must load only the trusted sibling, not CWD.
import importlib.util
_process_spec=importlib.util.spec_from_file_location("eon_native_process",Path(__file__).resolve().with_name("native_process.py"))
if _process_spec is None or _process_spec.loader is None:
    raise RuntimeError("Cannot load bundled native process supervisor")
native_process=importlib.util.module_from_spec(_process_spec)
_process_spec.loader.exec_module(native_process)

MAX_CSV=64*1024*1024
MAX_POINTS=3000
MAX_CELLS=2_000_000

def locate(root, launcher, legacy):
    name="eon-transient.exe" if os.name=="nt" else "eon-transient"
    candidates=[Path(legacy).parent/name,launcher/name]
    for build in ("build-transient","build-cmake","build","build-windows"):
        for subdir in ("Release","bin/Release","bin","","Debug"):
            candidates.append(root/build/subdir/name)
    return next((x for x in candidates if x.is_file()),root/"build-transient"/name)

def profile_path(root):
    options=[root/"experimental/transient-api/cases/cvsim21.json",
             root/"examples/cvsim21-transient.json"]
    return next((p for p in options if p.is_file()),options[0])

def obj(x,allowed,required=()):
    if not isinstance(x,dict) or set(x)-set(allowed) or not set(required)<=set(x):
        raise ValueError("瞬态配置字段无效")
    return x

def number(x,lo,hi,integer=False):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or not lo<=x<=hi:
        raise ValueError("瞬态数值超出范围")
    if integer and not isinstance(x,int):
        raise ValueError("采样频率必须是整数")
    return x

def flag(x):
    if not isinstance(x,bool):raise ValueError("布尔配置须为 true/false")
    return x

def checked_case(case,check_network,*,enforce_budget=True):
    obj(case,("schema_version","backend","duration_s","sample_hz","controls","model"),
        ("schema_version","backend","duration_s","sample_hz","controls","model"))
    if type(case["schema_version"]) is not int or case["schema_version"]!=1:
        raise ValueError("不支持的瞬态配置版本")
    duration=number(case["duration_s"],1e-6,120)
    hz=number(case["sample_hz"],1,2048,True)
    n=round(duration*hz)
    if n<1 or abs(duration*hz-n)>1e-9:
        raise ValueError("计算时间须为采样间隔的整数倍")
    ctl=case["controls"];m=case["model"];backend=case["backend"]
    if backend=="hybrid_bdf":
        obj(ctl,("adaptive","relative","absolute_factor","initial_dt","min_dt","max_dt"))
        if "adaptive" in ctl:flag(ctl["adaptive"])
        m=check_network(m)
        # Conservative upper estimate for expanded RCR and coronary states.
        columns=12*len(m["modules"])+4
    elif backend in ("bound_feedback_be","bound_feedback_trapezoid","hybrid_feedback_be","hybrid_feedback_bdf"):
        adaptive=backend in ("bound_feedback_trapezoid","hybrid_feedback_bdf")
        hybrid=backend in ("hybrid_feedback_be","hybrid_feedback_bdf")
        keys=("control_dt","max_dt","attempt_budget")
        if hybrid:keys+=("root_tol",)
        absolute_key="absolute_factor" if hybrid else "absolute"
        obj(ctl,keys+("min_dt","relative",absolute_key) if adaptive else keys)
        cadence=number(ctl.get("control_dt",.01),1e-12,1)
        max_dt=number(ctl.get("max_dt",.001),1e-12,cadence)
        if adaptive:
            number(ctl.get("min_dt",1e-7),1e-14,max_dt)
            number(ctl.get("relative",1e-6),1e-14,.999999999999)
            number(ctl.get(absolute_key,1e-6 if hybrid else 1e-7),1e-14,1)
        if "attempt_budget" in ctl:number(ctl["attempt_budget"],1,2_000_000,True)
        obj(m,("network","bindings"),("network","bindings"))
        network=check_network(m["network"])
        bindings=m["bindings"]
        if not isinstance(bindings,list) or len(bindings)>256:
            raise ValueError("反馈绑定数量无效")
        names=set();targets=set()
        keys=("name","sensor","target","kind","setpoint","filter_tau","gain","tau","delay","lower","upper")
        for b in bindings:
            obj(b,keys,keys)
            for k in ("name","sensor","target","kind"):
                if not isinstance(b[k],str) or not b[k].strip() or "\0" in b[k]:
                    raise ValueError("反馈名称或引用无效")
            if not re.fullmatch(r"[A-Za-z0-9_]+",b["name"]) or b["name"] in names:
                raise ValueError("反馈绑定名须唯一且仅包含英文字母、数字和下划线")
            names.add(b["name"])
            kind=b["kind"]
            if kind not in ("heart_rate","resistance_scale","elastance_scale","unstressed_volume"):
                raise ValueError("未知反馈执行器")
            if kind=="heart_rate" and b["target"]!="heart_rate":
                raise ValueError("心率目标须为 heart_rate")
            target=(kind,b["target"])
            if target in targets:raise ValueError("重复反馈执行器目标")
            targets.add(target)
            for k in ("setpoint","gain","lower","upper"):number(b[k],-1e12,1e12)
            if hybrid and kind=="heart_rate" and not 1<=b["lower"]<=b["upper"]<=1000:
                raise ValueError("Hybrid 心率上下限须在 1 至 1000 bpm 内")
            for k in ("filter_tau","tau"):number(b[k],1e-12,1e12)
            number(b["delay"],0,1e12)
            if b["lower"]>b["upper"] or b["lower"]<0 or (kind!="unstressed_volume" and b["lower"]==0):
                raise ValueError("反馈执行器边界无效")
        columns=(20 if hybrid else 12)*len(network["modules"])+8+4*len(bindings)+(6 if adaptive and hybrid else 0)
    elif backend=="cvsim21_events":
        obj(ctl,("relative","volume_atol","pressure_atol","control_hz","max_dt","min_dt"))
        obj(m,("parameters","initial_pressure_mmHg","feedback","tilt"),
            ("parameters","initial_pressure_mmHg","feedback","tilt"))
        for k,size in (("parameters",153),("initial_pressure_mmHg",21)):
            if not isinstance(m[k],list) or len(m[k])!=size:
                raise ValueError("CVSim-21 参数向量长度无效")
            for x in m[k]:number(x,-1e12,1e12)
        flag(m["feedback"])
        tilt=obj(m["tilt"],("enabled","start_s","ramp_s","hold_s","angle_deg"),("enabled",))
        flag(tilt["enabled"])
        for k,lo,hi in (("start_s",0,120),("ramp_s",1e-6,120),("hold_s",0,120),("angle_deg",0,90)):
            if k in tilt:number(tilt[k],lo,hi)
        control=number(ctl.get("control_hz",256),16,2048,True)
        if control&(control-1) or control%hz:
            raise ValueError("控制频率须为 2 的整数次幂，输出频率须整除控制频率")
        columns=128
    else:
        raise ValueError("未知瞬态后端")
    for k,x in ctl.items():
        if k not in ("adaptive","control_hz","attempt_budget"):
            number(x,1e-14,120 if k.endswith("_dt") else 1.)
    if enforce_budget and (n+1)*columns>MAX_CELLS:
        raise ValueError("瞬态输出过大，请降低输出频率、计算时长或使用命令行")
    return case,n+1

def read_bounded(path,maximum=MAX_CSV):
    if not path.is_file() or path.stat().st_size>maximum:
        raise RuntimeError("求解器输出缺失或超过大小限制")
    return path.read_bytes()

def parse_outputs(folder,stdout,case,expected):
    summary=json.loads(read_bounded(folder/"summary.json",1024*1024))
    if summary!=json.loads(stdout) or summary.get("schema_version")!=1 or summary.get("backend")!=case["backend"] \
            or summary.get("status")!="completed_transient" or summary.get("time_basis")!="absolute_seconds" \
            or summary.get("initial_sample_included") is not True:
        raise RuntimeError("瞬态求解器完成状态不一致")
    for k in ("duration_s","initial_inventory_ml","final_inventory_ml","external_net_ml","max_balance_error_ml"):
        if not isinstance(summary.get(k),(float,int)) or isinstance(summary[k],bool) or not math.isfinite(summary[k]):
            raise RuntimeError("瞬态摘要数值无效")
    if abs(summary["duration_s"]-case["duration_s"])>1e-9 or not 0<=summary["max_balance_error_ml"]<=1e-7:
        raise RuntimeError("瞬态计算时长或守恒核对失败")
    for k in ("event_count","accepted_steps","rejected_steps"):
        if type(summary.get(k)) is not int or summary[k]<0:
            raise RuntimeError("瞬态统计无效")
    channels=summary.get("channels")
    if not isinstance(channels,list) or not channels or len(channels)*expected>MAX_CELLS:
        raise RuntimeError("瞬态通道数量无效")
    if any(not isinstance(c,dict) or not isinstance(c.get("name"),str) or not c["name"]
           or not isinstance(c.get("unit"),str) or not c["unit"] for c in channels):
        raise RuntimeError("瞬态通道元数据无效")
    names=[c["name"] for c in channels]
    if names[0]!="time_s" or len(set(names))!=len(names) or not {"inventory_ml","external_net_ml","balance_residual_ml"}<=set(names):
        raise RuntimeError("瞬态通道定义无效")
    raw=read_bounded(folder/"waveform.csv")
    stream=csv.reader(io.StringIO(raw.decode("utf-8")))
    if next(stream,[])!=names:raise RuntimeError("瞬态 CSV 表头不匹配")
    count=min(expected,MAX_POINTS)
    keep={i*(expected-1)//(count-1) for i in range(count)}
    series={k:[] for k in names}
    size=0;bal=names.index("balance_residual_ml")
    for size,row in enumerate(stream,1):
        if size>expected or len(row)!=len(names):raise RuntimeError("瞬态 CSV 行列数无效")
        try:v=[float(x) for x in row]
        except ValueError as exc:raise RuntimeError("瞬态 CSV 数值无效") from exc
        if not all(math.isfinite(x) for x in v) or abs(v[0]-(size-1)/case["sample_hz"])>1e-10 or abs(v[bal])>1e-7:
            raise RuntimeError("瞬态时间网格、数值或守恒无效")
        if size-1 in keep:
            for k,x in zip(names,v):series[k].append(x)
    if size!=expected:raise RuntimeError("瞬态波形不完整")
    evraw=read_bounded(folder/"events.csv")
    if len(evraw)+len(raw)>MAX_CSV:raise RuntimeError("瞬态输出总量超过 64 MiB")
    events=csv.reader(io.StringIO(evraw.decode("utf-8")))
    if next(events,[])!=["time_s","subject","kind"]:raise RuntimeError("瞬态事件表头无效")
    preview=[];last=-1.;event_count=0
    for row in events:
        if len(row)!=3:raise RuntimeError("瞬态事件列数无效")
        try:t=float(row[0])
        except ValueError as exc:raise RuntimeError("瞬态事件时间无效") from exc
        if not math.isfinite(t) or not 0<=t<=case["duration_s"]+1e-10 or t<last-1e-12 or not row[1] or not row[2]:
            raise RuntimeError("瞬态事件无效")
        last=t;event_count+=1
        if len(preview)<500:preview.append({"time_s":t,"subject":row[1],"kind":row[2]})
    if event_count!=summary["event_count"]:raise RuntimeError("瞬态事件数量不匹配")
    return dict(summary=summary,series=series,event_preview=preview),raw,evraw

def solve(executable,case,check_network):
    case,count=checked_case(case,check_network)
    if not Path(executable).is_file() or not os.access(executable,os.X_OK):
        raise RuntimeError("瞬态求解器不可用，请编译 eon-transient 或使用 --transient 指定")
    with TemporaryDirectory(prefix="eon-transient-") as folder:
        root=Path(folder);path=root/"case.json";out=root/"result"
        path.write_text(json.dumps(case,ensure_ascii=False,allow_nan=False),encoding="utf-8")
        p=native_process.run_bounded([str(executable),str(path),"--out",str(out)],
                                     cwd=root,timeout=90,output_limit=MAX_CSV+1024*1024)
        if p.returncode!=0:
            raise ValueError(p.stderr.decode("utf-8",errors="replace").strip()[:2000] or "瞬态求解失败")
        return parse_outputs(out,p.stdout,case,count)
