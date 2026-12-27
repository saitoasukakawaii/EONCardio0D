#!/usr/bin/env python3
"""Loopback-only bridge between the graph editor and the native EONCardio0D CLI."""
import argparse
import csv
import errno
import io
import json
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit
import webbrowser

import yaml

# The packaged launcher uses isolated Python (-I); it deliberately does
# not add the script directory to sys.path. Load this one trusted sibling
# explicitly rather than importing from the launch working directory.
import importlib.util
_bridge_spec=importlib.util.spec_from_file_location("eon_transient_bridge",Path(__file__).resolve().with_name("transient_bridge.py"))
if _bridge_spec is None or _bridge_spec.loader is None:
    raise RuntimeError("Cannot load bundled transient bridge")
transient_bridge=importlib.util.module_from_spec(_bridge_spec)
_bridge_spec.loader.exec_module(transient_bridge)
_mixed_spec=importlib.util.spec_from_file_location("eon_multiscale_bridge",Path(__file__).resolve().with_name("multiscale_bridge.py"))
if _mixed_spec is None or _mixed_spec.loader is None:
    raise RuntimeError("Cannot load bundled multiscale bridge")
multiscale_bridge=importlib.util.module_from_spec(_mixed_spec)
_mixed_spec.loader.exec_module(multiscale_bridge)
_suite_spec=importlib.util.spec_from_file_location("eon_suite_inverse",Path(__file__).resolve().with_name("suite_inverse.py"))
if _suite_spec is None or _suite_spec.loader is None:
    raise RuntimeError("Cannot load bundled suite inverse bridge")
suite_inverse=importlib.util.module_from_spec(_suite_spec)
_suite_spec.loader.exec_module(suite_inverse)
_medical_spec=importlib.util.spec_from_file_location("eon_suite_medical",Path(__file__).resolve().with_name("suite_medical.py"))
if _medical_spec is None or _medical_spec.loader is None:
    raise RuntimeError("Cannot load bundled medical mesh bridge")
suite_medical=importlib.util.module_from_spec(_medical_spec)
_medical_spec.loader.exec_module(suite_medical)


def locate_solver(root, launcher, windows):
    """Search only the application and its build tree, never the launch CWD."""
    filename = "eon-cardio0d.exe" if windows else "eon-cardio0d"
    if windows:
        # PyInstaller ships the standalone CLI beside the GUI executable.
        # CMake may also insert a configuration directory in multi-config builds.
        candidates = [launcher / filename]
        for build in ("build-windows", "build", "build-cmake"):
            for subdir in ("portable/Release/EONCardio0D", "Release", "bin/Release",
                           "bin", "", "RelWithDebInfo", "Debug", "portable/Debug/EONCardio0D"):
                candidates.append(root / build / subdir / filename)
    else:
        candidates = [root / "build" / filename, root / "build-cmake" / filename]
    return next((p for p in candidates if p.is_file()), root / "build" / filename)


ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])).resolve()
LAUNCHER = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
STATIC = ROOT / "gui/static"
_plot_spec = importlib.util.spec_from_file_location("eon_plot_bridge", Path(__file__).with_name("plot_bridge.py"))
plot_bridge = importlib.util.module_from_spec(_plot_spec)
_plot_spec.loader.exec_module(plot_bridge)
EXAMPLES = {p.stem: p for p in sorted((ROOT / "examples").glob("*.yaml"))}
# Only publish the explicitly verified circuits. Scripts and literature
# protocols under validation/ are not standalone fixed-rate models.
VERIFIED = ("shi_hose_2009", "regazzoni", "cvsim6")
for stem in VERIFIED:
    path = ROOT / "examples" / "verified" / (stem+".yaml")
    if path.is_file():
        EXAMPLES[stem] = path
# Portable builds stage these configurations directly under examples.
EXAMPLES.update({p.stem: p for p in sorted((ROOT / "validation/lechuga/cases").glob("ph*.yaml"))})
for stem, fixture in (("periodic_rcr", "periodic-boundaries/rcr.yaml"),
                      ("uniform_vessel", "periodic-boundaries/vessel.yaml"),
                      ("flow_transfer", "ozturk2022/transfer/loop.yaml"),
                      ("cabg_75", "cabg2025/compact/level_75.json")):
    path = ROOT / "validation/literature-refresh" / fixture
    if path.is_file():
        EXAMPLES[stem] = path
DEFAULT_EON = locate_solver(ROOT, LAUNCHER, os.name == "nt")
DEFAULT_PORT = 8765
# Windows registry mappings may give .js and .css types rejected by nosniff.
STATIC_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
MAX_REQUEST = 1024 * 1024
MAX_CSV = 64 * 1024 * 1024
MAX_POINTS = 3000

# Modules contain flat scalar fields. Periodic boundary samples live beside
# the modules. The CLI checks the constitutive laws and hydraulic topology.
COUNTS = {"steps_per_cycle", "min_cycles", "max_cycles", "stable_cycles", "rk4_substeps"}
SETTINGS = COUNTS | {"title", "hr", "integrator", "tol", "cycle_norm", "leaflet_contact"}
TEXT = set("title type name activation from to atrium ventricle la lv ra rv heart wall outlet resistance "
           "integrator cycle_norm leaflet_contact".split())
STORAGE = "Vinit V0 Pext"
FIELD_SPEC = {
    "Chamber": STORAGE + " Ep Ea activation S Slope start rise fall",
    "C": STORAGE + " C beta", "Junction": "Qsource", "Pressure": "P",
    "FlowSource": "from to",
    "Stenosis": "from to length_m diameter_m diameter_reduction density_kg_m3 viscosity_pa_s R_series Qinit",
    "RC": STORAGE + " from to R K C", "RCL": STORAGE + " from to R K C L Qinit",
    "UniformVessel": "from to length_m radius_m wall_m young_pa density_kg_m3 viscosity_pa_s Pref Pinit Pext Qinit",
    "RCR": STORAGE + " from to Rp Rd C", "R": "from to R K",
    "RL": "from to R K L Qinit", "Valve": "from to R K L Qinit",
    "Orifice": "from to CQ", "Leaflet": "from to CQ Kp Kf Kb Kv min_deg max_deg ref_deg",
    "MynardHeart": "la lv ra rv Kpc Vpc0 Phi Vextra",
    "MynardValve": "from to Amax Amin length Kvo Kvc rho zeta0 Qinit",
    "Bed": "from to R0 Ptm0 Pzf Pext",
    "CoronaryLayer": "from to resistance depth alpha C1 C2 V1 V2 R1 Rm R2 Ptm1 Ptm2",
    "Diaphragm": "atrium ventricle mass area Ke Kf Ksta Kstv"
}
FIELD_SPEC["RLC"] = FIELD_SPEC["RCL"]


def unique(pairs):
    result = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise ValueError(f"配置键重复或格式错误：{key!r}")
        result[key] = value
    return result


class InputLoader(yaml.SafeLoader):
    # Do not interpret node names like NO or dates using YAML 1.1 rules.
    yaml_implicit_resolvers = {}

    def construct_mapping(self, node, deep=False):
        return unique(self.construct_pairs(node, deep=deep))

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or getattr(self.peek_event(), "tag", None):
            raise ValueError("请展开 YAML 别名并移除显式标签后再导入")
        node = super().compose_node(parent, index)
        # yaml-cpp reads text fields verbatim, including names such as 09 and 1e5.
        if (isinstance(index, yaml.ScalarNode) and index.value in TEXT
                and isinstance(node, yaml.ScalarNode) and node.tag != "tag:yaml.org,2002:null"):
            node.tag = self.DEFAULT_SCALAR_TAG
        return node


# Match decimal counts, 1e-5 and 1.0e-05 without converting 010 to octal.
InputLoader.add_implicit_resolver("tag:yaml.org,2002:null", re.compile(r"^(?:null|Null|NULL|~|)$"), None)
InputLoader.add_implicit_resolver("tag:yaml.org,2002:int", re.compile(r"^-?[0-9]+$"), None)
InputLoader.add_constructor("tag:yaml.org,2002:int", lambda loader, node: int(node.value, 10))
InputLoader.add_implicit_resolver("tag:yaml.org,2002:float",
                                 re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$"), None)


class NetworkInputLoader(InputLoader):
    """Preserve explicit booleans in the supported native network fields.

    InputLoader deliberately removes YAML 1.1 boolean resolution to protect
    identifiers in 0D input. The mixed-network editor needs genuine boolean
    flags; recognize only unquoted lowercase true/false in those fields.
    Never promote quoted strings, 0/1, null, yes/no, or missing flags.
    """
    def compose_node(self, parent, index):
        node = super().compose_node(parent, index)
        if (isinstance(index, yaml.ScalarNode)
                and index.value in {"couplingConservativeJunctions", "wellBalancedArtery"}
                and isinstance(node, yaml.ScalarNode)
                and node.style is None
                and node.tag == self.DEFAULT_SCALAR_TAG
                and node.value in ("true", "false")):
            node.tag = "tag:yaml.org,2002:bool"
        return node


def parse_native_network(text):
    cfg = yaml.load(text, Loader=NetworkInputLoader)
    if not isinstance(cfg, dict) or not isinstance(cfg.get("network"), list):
        raise ValueError("Expected native 1D network map")
    try:
        json.dumps(cfg, allow_nan=False)
    except (ValueError, TypeError) as e:
        raise ValueError("Native network must contain finite JSON-compatible data") from e
    return cfg


def check_fields(obj, allowed, context):
    for key, value in obj.items():
        if key not in allowed:
            raise ValueError(f"{context} 未知字段 {key}")
        if key in TEXT:
            if not isinstance(value, str) or not value.strip() or "\0" in value:
                raise ValueError(f"{context}.{key} 需要非空文本")
        elif key in COUNTS:
            minimum = 1 if key in ("stable_cycles", "rk4_substeps") else 2
            if type(value) is not int or not minimum <= value <= 2147483647:
                raise ValueError(f"{context}.{key} 需要不小于 {minimum} 的 32 位整数")
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{context}.{key} 需要有限数值")


def check_boundaries(waves, modules, period):
    if not isinstance(waves, list) or len(waves) > 2 * len(modules):
        raise ValueError("周期边界需要列表，每个节点最多两个通道")
    ports, required = set(), set()
    for m in modules:
        kind = m["type"]
        if kind in ("Pressure", "Junction"):
            ports.add((m["name"], "pressure" if kind == "Pressure" else "flow"))
        elif kind == "FlowSource":
            target = (m["name"], "transfer")
            if target in required:
                raise ValueError("流量源名称重复")
            required.add(target)
            ports.add(target)
        elif kind in ("C", "RCR", "RC", "RCL", "RLC", "UniformVessel"):
            name = m["name"] if kind in ("C", "RCR") else m["from"]
            ports.update(((name, "injection"), (name, "reference")))
    seen = set()
    for wave in waves:
        if not isinstance(wave, dict) or set(wave) != {"name", "kind", "samples"}:
            raise ValueError("周期边界需要 name、kind 和 samples")
        name, kind, points = wave["name"], wave["kind"], wave["samples"]
        if not isinstance(name, str) or not isinstance(kind, str) or (name, kind) not in ports:
            raise ValueError("周期边界与模块不匹配")
        if (name, kind) in seen:
            raise ValueError(f"{name} 的 {kind} 边界重复")
        seen.add((name, kind))
        if not isinstance(points, list) or not 2 <= len(points) <= 20001:
            raise ValueError(f"{name} 需要 2 至 20001 个采样点")
        last = -1
        for pair in points:
            if (not isinstance(pair, list) or len(pair) != 2 or
                    not all(type(x) in (float, int) and math.isfinite(x) for x in pair) or pair[0] <= last):
                raise ValueError(f"{name} 的每行需要两个有限数，时间必须严格递增")
            last = pair[0]
        initial = points[0][1]
        if (points[0][0] != 0 or abs(last-period) > 1e-8*period or points[-2][0] >= period or
                abs(points[-1][1]-initial) > 1e-8*max(1., abs(initial))):
            raise ValueError(f"{name} 需要覆盖一个心动周期，且首尾数值一致")
    if required - seen:
        name, _ = min(required - seen)
        raise ValueError(f"流量源 {name} 需要一条 transfer 波形")


def checked(cfg):
    if not isinstance(cfg, dict) or "hr" not in cfg:
        raise ValueError("模型需要包含 hr 和 modules 的配置对象")
    check_fields({k: v for k, v in cfg.items() if k not in ("modules", "boundaries")}, SETTINGS, "模型")
    if cfg["hr"] <= 0 or not math.isfinite(60./cfg["hr"]) or not 0 < cfg.get("tol", 1e-5) < 1:
        raise ValueError("心率须为正，收敛阈值须在 0 与 1 之间")
    if cfg.get("integrator", "backward_euler") not in ("backward_euler", "rk4"):
        raise ValueError("未知积分器")
    if cfg.get("cycle_norm", "peak") not in ("peak", "relative_l2"):
        raise ValueError("未知周期误差计算方式")
    if cfg.get("leaflet_contact", "end_step") not in ("end_step", "bounded"):
        raise ValueError("未知瓣叶接触处理方式")
    if "leaflet_contact" in cfg and cfg.get("integrator") != "rk4":
        raise ValueError("leaflet_contact 仅适用于 rk4")
    if "rk4_substeps" in cfg and cfg.get("integrator") != "rk4":
        raise ValueError("rk4_substeps 仅适用于 rk4")
    if cfg.get("min_cycles", 2) > cfg.get("max_cycles", 80):
        raise ValueError("最小周期数不能大于最大周期数")
    if cfg.get("stable_cycles", 1) >= cfg.get("max_cycles", 80):
        raise ValueError("连续达标拍数 stable_cycles 必须小于 max_cycles")
    modules = cfg.get("modules")
    if not isinstance(modules, list) or not 1 <= len(modules) <= 256:
        raise ValueError("图形界面支持 1 至 256 个模块")
    for i, m in enumerate(modules):
        if not isinstance(m, dict) or not isinstance(m.get("type"), str) or m["type"] not in FIELD_SPEC:
            raise ValueError(f"模块 {i+1} 的类型缺失或不受支持")
        allowed = {"type", "name", *FIELD_SPEC[m["type"]].split()}
        optional = {"V0", "Pext", "K", "Qinit", "S", "Slope", "Qsource", "beta", "Pactive", "min_deg"}
        if m["type"] == "Valve":
            optional.add("L")
        if m["type"] == "UniformVessel":
            optional.add("Pref")
        if m["type"] == "Stenosis":
            optional.add("R_series")
        if m["type"] == "CoronaryLayer":
            optional.add("resistance")
            if "ventricle" in m:
                allowed.add("ventricle")
                if "outlet" in m or "R_source" in m:
                    allowed.update(("outlet", "R_source"))
            else:
                allowed.update(("heart", "wall"))
            if m.get("resistance", "volume") not in ("volume", "fixed"):
                raise ValueError(f"模块 {i+1} 的 resistance 须为 volume 或 fixed")
        if m["type"] == "MynardValve":
            optional.add("zeta0")
        if m["type"] == "Chamber" and m.get("activation") == "cosine":
            allowed.add("Pactive")
        if m["type"] == "Chamber" and m.get("activation") == "mynard":
            allowed -= {"rise", "fall", "Pext", "S", "Slope"}
            allowed.update({"tau1", "tau2", "m1", "m2", "Ks", "kappa", "muAV"})
        elif m["type"] == "Chamber" and m.get("activation") == "two_hill":
            allowed -= {"rise", "fall"}
            allowed.update({"tau1", "tau2", "m1", "m2"})
        elif m["type"] == "Chamber" and m.get("activation") != "cosine":
            if m.get("activation") not in ("liang_atrium", "liang_ventricle"):
                raise ValueError(f"模块 {i+1} 的 activation 缺失或不受支持")
            allowed -= {"start", "rise", "fall"}
        check_fields(m, allowed, f"模块 {i+1}")
        missing = allowed - optional - m.keys()
        if missing:
            raise ValueError(f"模块 {i+1} 缺少 {', '.join(sorted(missing))}")
        if m["type"] == "Stenosis" and not (
                0 < m["diameter_reduction"] < 1 and m.get("R_series", 0) >= 0 and
                min(m[k] for k in ("diameter_m", "length_m", "density_kg_m3", "viscosity_pa_s")) > 0):
            raise ValueError(f"模块 {i+1} 请检查狭窄几何及流体参数，直径减少比例须在 0 和 1 之间")
        if m["type"] == "CoronaryLayer" and "R_source" in m and m["R_source"] <= 0:
            raise ValueError(f"模块 {i+1} 的 R_source 须为正数")
    check_boundaries(cfg.get("boundaries", []), modules, 60./cfg["hr"])
    return cfg


def parse_model(text):
    if not isinstance(text, str):
        raise ValueError("请输入 YAML 或 JSON 文本")
    try:
        config = json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError:
        config = yaml.load(text, Loader=InputLoader)
    return checked(config)


def as_yaml(cfg):
    return yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False, width=120)


def sinus_landmarks(cfg):
    # Do not label a modified patient model as the published Sharma test.
    for name in ("sharma","sharma_sinus_fit","joint_sharma"):
        path = EXAMPLES.get(name)
        if path and cfg == parse_model(path.read_text(encoding="utf-8")):
            source = ROOT/"validation/replay/sharma-sinus/fig2a.csv"
            if not source.is_file():
                source = ROOT/"examples/reference/fig2a.csv"
            if not source.is_file():
                return []
            with source.open(encoding="utf-8") as stream:
                return [[(float(r["x"])-116.67)/494.26,(580.48-float(r["y"]))/3.2358]
                        for r in csv.DictReader(stream) if r["region"] in ("trough","crest")]
    return []


def valve_window(series):
    """Use the last seated state after forward opening, never a flow sign change."""
    angle, q = series["Theta_rad_AV"], series["Q_AV"]
    t = series["phase_s"]
    start = next((j+1 for j in reversed(range(len(t))) if angle[j]>0),0)
    if not 0 < start < len(t)-1 or t[-1]-t[start] < .01:
        return None
    if max(q[:start])<=0 or any(x != 0 for x in q[start:]):
        return None
    lo = next(i for i,v in enumerate(t) if v >= t[start]-.030-1e-12)
    hi = next((i for i,v in enumerate(t) if v > t[start]+.100+1e-12),len(t))
    if hi-lo<8:
        return None
    return dict(time=t[start], series={k:series[k][lo:hi] for k in ("phase_s","P_AO","P_SA")})


def chart_data(raw, steps, window=None):
    # Keep the first and last step and use the same phase grid for all signals.
    count = min(MAX_POINTS, steps)
    keep = {i * (steps-1) // (count-1) for i in range(count)}
    stream = csv.reader(io.StringIO(raw.decode("utf-8")))
    headers = next(stream, [])
    if not headers or headers[0] != "phase_s" or len(set(headers)) != len(headers):
        raise RuntimeError("求解器输出列无效")
    cols = {k: [] for k in headers}
    fields = ("phase_s", "Theta_rad_AV", "Q_AV", "P_AO", "P_SA")
    full = {k:[] for k in fields} if window is not None and set(fields)<=set(cols) else {}
    selected = [(headers.index(k),values) for k,values in full.items()]
    size = 0
    for size, row in enumerate(stream, 1):
        if len(row) != len(headers):
            raise RuntimeError("求解器波形列缺失")
        for j,values in selected:
            values.append(float(row[j]))
        if size-1 in keep:
            for name, value in zip(headers, row):
                cols[name].append(float(value))
    if size != steps:
        raise RuntimeError("求解器波形步数不完整")
    if full:
        detail = valve_window(full)
        if detail:
            window.update(detail)
    return cols


def tree_wave_summary(raw, body):
    """Bind native interval means to the requested grid and external port identities."""
    steps, duration = body["steps"], body["duration"]
    waves = {"n"+str(w["node"]): w for w in body["waves"]}
    inlets = {"n"+str(v["sn"]) for v in body["config"]["network"] if "inlet" in v}
    # The writer emits plain numeric fields. Use the same unquoted dialect
    # as the browser and accept complete P/Q pairs in any native port order.
    lines = raw.split("\n")
    if lines[-1] == "":
        lines.pop()
    header = lines[0].split(",") if lines else []
    if (len(lines) != steps+1 or len(header) != 3+2*len(waves)
            or header[:3] != ["start_s", "end_s", "volume_residual_m3"]):
        raise ValueError("原生端口结果表头或区间数不匹配")
    columns = {}
    for j in range(3, len(header), 2):
        name = header[j].removesuffix("_Pa")
        if (name not in waves or name in columns
                or header[j:j+2] != [name+"_Pa", name+"_m3_s"]):
            raise ValueError("原生端口编号、单位或压力流量列不匹配")
        columns[name] = j
    rows = []
    previous = 0.
    numeric = re.compile(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
    for i, line in enumerate(lines[1:], 1):
        fields = line.split(",")
        if len(fields) != len(header) or not all(numeric.fullmatch(x) for x in fields):
            raise ValueError(f"原生端口第 {i} 区间存在无效数值或缺列")
        row = list(map(float, fields))
        start, end = row[:2]
        target = duration*(i/steps)
        if not all(map(math.isfinite, row)):
            raise ValueError(f"原生端口第 {i} 区间存在非有限数值")
        if start != previous or end <= start or abs(end-target) > 16*math.ulp(target):
            raise ValueError(f"原生端口第 {i} 区间与试算时间网格不匹配")
        previous = end
        rows.append(row)

    def boundary_means(samples):
        # Integrate the prescribed piecewise-linear trace across every knot.
        # One moving cursor keeps total work linear in samples + intervals.
        k = 0
        for start, end, *_ in rows:
            left = start
            parts = []
            while left < end:
                if k+1 == len(samples):
                    raise ValueError("边界数据未覆盖求解结果")
                t0, v0 = samples[k]
                t1, v1 = samples[k+1]
                right = min(t1, end)
                fraction = ((left-t0)*.5 + (right-t0)*.5)/(t1-t0)
                parts.append(((1-fraction)*v0 + fraction*v1)*((right-left)/(end-start)))
                if right == t1:
                    k += 1
                left = right
            yield math.fsum(parts)

    ports = []
    for name, wave in waves.items():
        j = columns[name]
        imposed = j if wave["kind"] == "pressure" else j+1
        error = max(abs(row[imposed]-expected) for row, expected in
                    zip(rows, boundary_means(wave["samples"])))
        volume = math.fsum((r[1]-r[0])*r[j+1] for r in rows)
        pressure = math.fsum((r[1]-r[0])/previous*r[j] for r in rows)
        flow = volume/previous
        if not all(map(math.isfinite, (error, volume, pressure, flow))):
            raise ValueError("原生端口统计超出数值范围")
        ports.append(dict(port=name, end="inlet" if name in inlets else "outlet",
                          prescribed=wave["kind"], mean_pressure_pa=pressure,
                          mean_axial_flow_m3_s=flow, axial_volume_m3=volume,
                          max_abs_imposed_mean_error_si=error))
    return dict(duration_s=previous, intervals=steps, ports=ports,
                peak_abs_interval_residual_m3=max(abs(r[2]) for r in rows),
                sum_abs_interval_residual_m3=math.fsum(abs(r[2]) for r in rows),
                signed_residual_m3=math.fsum(r[2] for r in rows))


def tree_wave(jobs, body):
    """Accept only the in-memory, external-terminal subset. Never pass native file options."""
    def check(ok, reason="无效的血管树或波形"):
        if not ok:
            raise ValueError(reason)

    def number(value):
        return type(value) in (int, float) and math.isfinite(value)

    check(set(body) == {"duration", "steps", "config", "waves"})
    duration, steps, config, waves = (body[k] for k in ("duration", "steps", "config", "waves"))
    check(number(duration) and 0 < duration <= 60 and type(steps) is int and 1 <= steps <= 10000)
    check(isinstance(config, dict) and set(config) == {"network", "blood", "solver"})
    vessels, blood, solver = config["network"], config["blood"], config["solver"]
    check(isinstance(blood, dict) and set(blood) == {"rho", "mu", "sigma"} and blood["sigma"] == .5
          and all(number(x) and x > 0 for x in blood.values()))
    check(isinstance(solver, dict) and set(solver) == {"Period", "Ccfl", "couplingConservativeJunctions"}
          and solver["couplingConservativeJunctions"] is True and number(solver["Period"]) and solver["Period"] > 0
          and number(solver["Ccfl"]) and 0 < solver["Ccfl"] <= 1)
    check(isinstance(vessels, list) and 1 <= len(vessels) <= 256)
    names, nodes, cells = set(), {}, 0
    for v in vessels:
        check(isinstance(v, dict) and isinstance(v.get("label"), str) and
              re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", v["label"]) and v["label"] not in names)
        names.add(v["label"])
        keys = {"label", "sn", "tn", "M", "L", "h0", "E"}
        if "vesselType" in v:
            check(v["vesselType"] == "vein" and v.get("Pd", 0) == 0)
            keys.update({"vesselType", "R0", "Pinit"})
            if "Pd" in v:
                keys.add("Pd")
        elif "Rp" in v:
            check(v.get("wellBalancedArtery") is True)
            keys.update({"Rp", "Rd", "Pd", "wellBalancedArtery"})
        else:
            keys.update({"R0", "Pd"})
        check(set(v) - {"inlet", "outletType"} == keys)
        for key in keys - {"label", "vesselType", "wellBalancedArtery"}:
            check(number(v[key]) and (key == "Pd" or v[key] > 0))
        check(type(v["M"]) is int and 2 <= v["M"] <= 4000 and v["sn"] != v["tn"])
        cells += v["M"]
        for end, flag in [("sn", "inlet"), ("tn", "outletType")]:
            check(type(v[end]) is int and 1 <= v[end] <= 2*len(vessels))
            nodes.setdefault(v[end], []).append(v.get(flag, ""))
            check(flag not in v or v[flag] == "external")
    check(cells <= 100000 and sorted(nodes) == list(range(1, len(nodes)+1)))
    terminals = {k for k, ends in nodes.items() if len(ends) == 1}
    for k, ends in nodes.items():
        check(ends == (["external"] if k in terminals else [""]*len(ends)))
    check(isinstance(waves, list) and len(waves) == len(terminals) and 1 <= len(waves) <= 64
          and steps*len(waves) <= 100000, "每个外端口需要一条波形，输出总量上限为 10 万个端口采样")
    for w in waves:
        check(isinstance(w, dict) and set(w) == {"node", "kind", "samples"} and
              type(w["node"]) is int and w["node"] in terminals and w["kind"] in ("pressure", "flow"))
        terminals.remove(w["node"])
        samples = w["samples"]
        check(isinstance(samples, list) and len(samples) >= 2)
        last = -1
        for pair in samples:
            check(isinstance(pair, list) and len(pair) == 2 and all(number(x) for x in pair) and pair[0] > last)
            last = pair[0]
        check(samples[0][0] == 0 and last >= duration, "边界数据须覆盖整个时段")
    if not jobs.available:
        raise ValueError("需要含波形功能的原生多尺度运行时")
    if not jobs.slot.acquire(blocking=False):
        raise ValueError("已有计算正在运行")
    try:
        with TemporaryDirectory(prefix="eon-tree-") as folder:
            root = Path(folder)
            (root/"waves.json").write_text(json.dumps(body, allow_nan=False), encoding="utf-8")
            child = transient_bridge.native_process.run_bounded(
                [str(jobs.runner), "--tree-wave"], cwd=root, timeout=60, output_limit=12*1024*1024)
            if child.returncode or not (root/"ports.csv").is_file():
                raise ValueError("1D 波形求解失败，检查边界和运行时版本 " + child.stderr.decode("utf-8", "replace")[:500])
            raw = (root/"ports.csv").read_text(encoding="ascii")
            return {"csv": raw, "summary": tree_wave_summary(raw, body)}
    finally:
        jobs.slot.release()


class ModelServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR permits two active listeners on the same port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port, executable, transient=None, transient_profile=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.exe = Path(executable).resolve()
        self.transient = Path(transient or transient_bridge.locate(ROOT, LAUNCHER, self.exe)).resolve()
        self.transient_profile = Path(transient_profile or transient_bridge.profile_path(ROOT)).resolve()
        self.results = {}
        self.lock = Lock()
        self.slot = BoundedSemaphore(1)
        self.mixed_jobs=multiscale_bridge.Jobs(self.slot)
        self.suite_inverse=suite_inverse.InverseController(self.slot,os.environ.get("EON_SUITE_INVERSE_REGISTRY"))
        self.suite_medical=suite_medical.MedicalMeshController(self.slot,os.environ.get("EON_SUITE_MESH_REGISTRY"))

    def server_close(self):
        if hasattr(self,"suite_medical"):
            self.suite_medical.close()
        if hasattr(self,"suite_inverse"):
            self.suite_inverse.close()
        if hasattr(self,"mixed_jobs"):
            self.mixed_jobs.close()
        super().server_close()

    @property
    def available(self):
        return self.exe.is_file() and os.access(self.exe, os.X_OK)

    @property
    def transient_available(self):
        return self.transient.is_file() and os.access(self.transient, os.X_OK)

    def solve_transient(self, case):
        result, wave, events = transient_bridge.solve(self.transient, case, checked)
        token = secrets.token_hex(16)
        paths = {"csv": "/api/results/"+token+"-waveform.csv",
                 "event_csv": "/api/results/"+token+"-events.csv"}
        with self.lock:
            while self.results and (len(self.results)+2>4 or
                    sum(map(len,self.results.values()))+len(wave)+len(events)>MAX_CSV):
                del self.results[next(iter(self.results))]
            self.results[paths["csv"]]=wave
            self.results[paths["event_csv"]]=events
        return dict(result, **paths)

    def solve(self, cfg):
        if not self.available:
            raise RuntimeError("未找到可执行的 eon-cardio0d，请先编译或通过 --eon 指定路径")
        steps = cfg.get("steps_per_cycle", 800)
        if steps > 100000 or steps * len(cfg["modules"]) > 1000000:
            raise ValueError("图形界面的单拍数据量过大，请减少每拍步数或导出 YAML 运行命令行")
        if steps * cfg.get("rk4_substeps", 1) > 100000:
            raise ValueError("每拍步数乘以 RK4 子步数超过 100000，请导出 YAML 运行命令行")
        with TemporaryDirectory(prefix="eon-cardio-") as folder:
            path = Path(folder) / "model.yaml"
            path.write_text(as_yaml(cfg), encoding="utf-8")
            cmd = [str(self.exe), str(path), "--out", folder]
            types = [m["type"] for m in cfg["modules"]]
            if (sorted(types) == ["Junction", "Pressure", "RCR"] or
                    set(types).intersection({"FlowSource", "Stenosis", "CoronaryLayer"})):
                cmd.append("--diagnostics")
            if ("Stenosis" in types and not set(types).intersection({"MynardHeart", "MynardValve"})):
                cmd.append("--energy")
            if "Chamber" in types:
                cmd.append("--pv-work")

            def execute(args):
                return transient_bridge.native_process.run_bounded(
                    args, cwd=folder, timeout=90, output_limit=MAX_CSV+MAX_REQUEST, gui_log=True)

            proc = execute(cmd)
            # A user-selected older CLI can still supply the original chart.
            if (cmd[-1] == "--pv-work" and proc.returncode == 1 and
                    proc.stderr.strip() == b"eon-cardio0d: Unknown option --pv-work"):
                proc = execute(cmd[:-1])
            lines = proc.stderr.decode("utf-8", errors="replace").splitlines()
            native_log = [s[8:][:512] for s in lines if s.startswith("EON_RUN ")][:16]
            other = "\n".join(s for s in lines if not s.startswith("EON_RUN ")).strip()
            if os.name == "nt" and (proc.returncode & 0xffffffff) in (0xc0000135, 0xc000007b):
                raise RuntimeError("Windows 无法加载求解器，请检查依赖 DLL 和程序架构")
            if proc.returncode not in (0, 2):
                raise ValueError(other[:2000]
                                 or "求解器计算失败")
            summary = json.loads(proc.stdout)
            if summary.get("converged") != (proc.returncode == 0):
                raise RuntimeError("求解器返回的收敛状态不一致")
            file = path.with_suffix(".csv")
            if file.stat().st_size > MAX_CSV:
                raise ValueError("波形超过 64 MiB，请减少每拍步数")
            raw = file.read_bytes()
        # Restrict the view to an actual LV -> AV -> AO -> SA path with a
        # fully closing leaflet. Use the native time grid in this small window.
        ports = {m["name"]:m for m in cfg["modules"]}
        av = ports.get("AV",{})
        ao = ports.get("AO",{})
        eligible = (av.get("type")=="Leaflet" and av.get("from")=="LV" and av.get("to")=="AO"
                    and av.get("min_deg",0)==0 and ao.get("from")=="AO" and ao.get("to")=="SA")
        window = {}
        series = chart_data(raw, steps, window if eligible else None)
        if window:
            window["paper"] = sinus_landmarks(cfg)
        link = "/api/results/" + secrets.token_hex(16) + ".csv"
        with self.lock:
            while self.results and (len(self.results) >= 4 or
                                    sum(map(len, self.results.values())) + len(raw) > MAX_CSV):
                del self.results[next(iter(self.results))]
            self.results[link] = raw
        return dict(summary=summary, series=series, csv=link, closure=window or None,
                    native_log=native_log, warning=other[:1000])


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def reply(self, data, status=200, kind="application/json; charset=utf-8", filename=None):
        if isinstance(data, dict):
            data = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        if filename is not None:
            if not re.fullmatch(r"[a-z_.]+",filename):
                raise ValueError("Invalid native download filename")
            self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        elif kind.startswith("text/csv"):
            self.send_header("Content-Disposition", 'attachment; filename="eon-waveforms.csv"')
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        return (host in (f"127.0.0.1:{port}", f"localhost:{port}")
                and self.headers.get("Origin", "http://"+host) == "http://"+host
                and self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site"))

    def do_GET(self):
        if not self.local():
            return self.reply({"error": "仅允许本机同源访问"}, 403)
        path = urlsplit(self.path).path
        if path == "/api/plot":
            return self.reply({"available": plot_bridge.executable(ROOT) is not None})
        if path == "/api/suite/medical-mesh":
            return self.reply(self.server.suite_medical.snapshot())
        if path == "/api/suite/inverse":
            return self.reply(self.server.suite_inverse.snapshot())
        if path == "/api/multiscale":
            return self.reply({"available":self.server.mixed_jobs.available,"compiler_available":self.server.mixed_jobs.compiler_available,"inverse_available":self.server.mixed_jobs.inverse_available,"global_available":self.server.mixed_jobs.global_available,"campaign_service_id":self.server.mixed_jobs.service_id})
        campaign=re.fullmatch(r"/api/multiscale/campaign-jobs/([a-f0-9]{32})/([a-f0-9]{32})",path)
        if campaign:return self.reply(self.server.mixed_jobs.campaign_status(*campaign.groups()))
        mixed=re.fullmatch(r"/api/multiscale/jobs/([a-f0-9]{32})(?:/([a-z_.]+))?",path)
        if mixed:
            ident,name=mixed.groups()
            if name=="evidence.zip":
                raw=self.server.mixed_jobs.evidence_zip(ident)
                if raw is not None:return self.reply(raw,kind="application/zip",filename="native_evidence.zip")
                return self.reply({"error":"Native evidence missing, modified or not completed"},404)
            if name:
                raw=self.server.mixed_jobs.file(ident,name)
                if raw is not None:return self.reply(raw,kind="application/json" if name.endswith(".json") else "text/csv; charset=utf-8",filename=name)
            else:
                data=self.server.mixed_jobs.get(ident)
                if data is not None:return self.reply(data)
            return self.reply({"error":"Mixed job or result not found"},404)
        if path == "/api/transient":
            return self.reply(dict(available=self.server.transient_available, profile=self.server.transient_profile.is_file()))
        if path == "/api/transient/profile":
            profile=self.server.transient_profile
            if not profile.is_file():
                return self.reply({"error":"未找到 CVSim-21 配置"},404)
            try:
                case=json.loads(transient_bridge.read_bounded(profile,MAX_REQUEST),object_pairs_hook=unique)
                # Presets can be larger than the interactive output budget.
                # Enforce that budget only when the user submits a run.
                transient_bridge.checked_case(case,checked,enforce_budget=False)
                return self.reply({"case":case})
            except (ValueError,RuntimeError,OSError) as e:
                return self.reply({"error":str(e)[:2000]},500)
        if path == "/api/examples":
            return self.reply(dict(examples=list(EXAMPLES), solver=self.server.available))
        if path.startswith("/api/examples/"):
            example = EXAMPLES.get(path[len("/api/examples/"):])
            if example:
                return self.reply(dict(config=parse_model(example.read_text(encoding="utf-8"))))
        elif path.startswith("/api/results/"):
            with self.server.lock:
                raw = self.server.results.get(path)
            if raw:
                return self.reply(raw, kind="text/csv; charset=utf-8")
        elif re.fullmatch(r"/[A-Za-z0-9_./-]*", path):
            file = (STATIC / (path[1:] or "index.html")).resolve()
            if STATIC in file.parents and file.is_file():
                kind = STATIC_TYPES.get(file.suffix.lower())
                return self.reply(file.read_bytes(), kind=(kind + "; charset=utf-8") if kind
                                  else "application/octet-stream")
        self.reply({"error": "未找到文件，计算结果可能已过期"}, 404)

    def do_POST(self):
        if not self.local():
            return self.reply({"error": "仅允许本机同源访问"}, 403)
        if self.headers.get_content_type() != "application/json":
            return self.reply({"error": "请求需要 application/json"}, 415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST:
                return self.reply({"error": "请求正文须在 1 MiB 以内"}, 413)
            body = json.loads(self.rfile.read(length), object_pairs_hook=unique)
            if not isinstance(body, dict):
                raise ValueError("请求格式错误")
            if self.path == "/api/plot":
                return self.reply(plot_bridge.render(ROOT, body))
            if self.path == "/api/suite/medical-mesh":
                return self.reply(self.server.suite_medical.start(body),202)
            if self.path == "/api/suite/inverse":
                return self.reply(self.server.suite_inverse.start(body),202)
            if self.path == "/api/multiscale/tree-wave":
                return self.reply(tree_wave(self.server.mixed_jobs, body))
            if self.path == "/api/multiscale/parse-network":
                if set(body)!={"text"} or not isinstance(body["text"],str):raise ValueError("Native network requires text")
                return self.reply({"config":parse_native_network(body["text"])})
            if self.path == "/api/multiscale/compile":
                if set(body)!={"graph"}:raise ValueError("Compile request needs graph")
                return self.reply({"manifest":self.server.mixed_jobs.compile_preview(body["graph"])})
            if self.path == "/api/multiscale/studies":
                if set(body)!={"source_job","study"} or not isinstance(body["study"],dict):raise ValueError("Study requires source job and study")
                return self.reply(self.server.mixed_jobs.submit(study=body["study"],source_job=body["source_job"]),202)
            if self.path == "/api/multiscale/campaign-seal":
                return self.reply(self.server.mixed_jobs.seal_campaign(body))
            if self.path == "/api/multiscale/campaign-cancel":
                data=self.server.mixed_jobs.cancel_campaign(body)
                return self.reply(data if data is not None else {"error":"Campaign result expired"},200 if data else 404)
            if self.path == "/api/multiscale/campaign-jobs":
                return self.reply(self.server.mixed_jobs.submit(campaign=body),202)
            if self.path == "/api/multiscale/jobs":
                if set(body)!={"graph"}:raise ValueError("Mixed request needs graph")
                return self.reply(self.server.mixed_jobs.submit(body["graph"]),202)
            cancel=re.fullmatch(r"/api/multiscale/jobs/([a-f0-9]{32})/cancel",self.path)
            if cancel:
                if body:raise ValueError("Cancel body must be empty")
                data=self.server.mixed_jobs.cancel(cancel.group(1))
                return self.reply(data if data is not None else {"error":"Mixed job not found"},200 if data else 404)
            if self.path == "/api/parse":
                return self.reply(dict(config=parse_model(body.get("text"))))
            if self.path == "/api/yaml":
                return self.reply(dict(text=as_yaml(checked(body.get("config")))))
            if self.path == "/api/transient/run":
                if not self.server.slot.acquire(blocking=False):
                    return self.reply({"error":"求解器正在计算，请稍后重试"},409)
                try:
                    if set(body)!={"case"}:raise ValueError("瞬态请求须包含 case")
                    return self.reply(self.server.solve_transient(body["case"]))
                finally:
                    self.server.slot.release()
            if self.path == "/api/run":
                if not self.server.slot.acquire(blocking=False):
                    return self.reply({"error": "求解器正在计算，请稍后重试"}, 409)
                try:
                    return self.reply(self.server.solve(checked(body.get("config"))))
                finally:
                    self.server.slot.release()
            self.reply({"error": "未知请求"}, 404)
        except (ValueError, OverflowError, RecursionError, yaml.YAMLError) as e:
            self.reply({"error": str(e)[:2000]}, 400)
        except subprocess.TimeoutExpired:
            self.reply({"error": "计算超过 90 秒，请减少步数或使用命令行"}, 504)
        except (RuntimeError, OSError) as e:
            self.reply({"error": str(e)}, 500)


def bind_server(port, executable, transient=None, transient_profile=None):
    """An explicit port is binding. For a second default launch, find a free port."""
    try:
        return ModelServer(DEFAULT_PORT if port is None else port, executable, transient, transient_profile)
    except OSError as exc:
        busy = exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048
        if port is not None or not busy:
            raise
        return ModelServer(0, executable, transient, transient_profile)


def open_browser(url):
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"Cannot start the default browser. Open {url} manually.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eon", type=Path, default=DEFAULT_EON)
    parser.add_argument("--transient", type=Path, help="Optional eon-transient executable")
    parser.add_argument("--transient-profile", type=Path, help="Optional local CVSim-21 JSON profile")
    parser.add_argument("--port", type=int, help="Listen port (default 8765 if free, 0 for any free port)")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--workbench", choices=("home","0d","mixed","transient"), default="home",
                        help="Browser startup page (root API/editor remains unchanged)")
    args = parser.parse_args()
    with bind_server(args.port, args.eon, args.transient, args.transient_profile) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"EONCardio0D  {url}  (Ctrl+C to stop)", flush=True)
        if not server.available:
            print("Solver unavailable. Build eon-cardio0d or supply --eon PATH.", flush=True)
        if not args.no_browser:
            page={"home":"home.html","0d":"","mixed":"multiscale.html","transient":"transient.html"}[args.workbench]
            open_browser(url+page)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
