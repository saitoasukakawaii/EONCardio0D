"""Ethan Kung's CC BY 4.0 numerical inputs mapped to ordinary EON modules.

The two pinned archives are read as data. No extraction or code execution.
Only the published numerical inputs and derived model are needed for a run.
"""
from hashlib import sha256
import csv
from io import BytesIO
import json
from math import sqrt
from pathlib import Path
import re
from zipfile import ZipFile

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parents[2] / "experimental/kung"
ARCHIVES = {
    "A": (33079741, "df4fdaf185961ff152e20d3f6cf00b6812c6aa035748f4b940bdb605f5a309d3"),
    "B": (33143038, "8d91f1560e84ace3ecc326a72f79039327eb10753fd75ee2cab94daba831f86e"),
}
SOURCE = "feb51bd97be04fd31534bab9cf890ed53af0ca73c0b076e4fbea850bd467aa94"
DT = float(np.float32(.001) / np.float32(50))
STEPS = 600000
CASES = [body + str(met) for body in ARCHIVES for met in range(1, 7)]
NOTICE = ("Ethan Kung (2018), https://doi.org/10.17632/r654xpb8n2.1, "
          "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . "
          "Derived from generated inputs. Converted to EON units, states and harmonic convention.")


def checked(raw, digest):
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Unexpected archive or member. Check source version.")
    return raw


def read_history(path, body):
    length, digest = ARCHIVES[body]
    if path.stat().st_size != length:
        raise ValueError(f"Expected archived {body} workflow artifact")
    return ZipFile(BytesIO(checked(path.read_bytes(), digest)))


def receipt(body):
    return json.loads((HISTORY / f"receipt_{body}.json").read_text(encoding="utf8"))


def extract(paths):
    result = dict(attribution=NOTICE, source_sha256=SOURCE, workflows={}, cases={})
    for body in ARCHIVES:
        old = receipt(body)
        result["workflows"][body] = dict(run=old["run"], artifact=old["artifact"],
                                         sha256=ARCHIVES[body][1])
        with read_history(paths[body], body) as z:
            src = checked(z.read("source/download_00.bin"), SOURCE)
            with ZipFile(BytesIO(src)) as package:
                ref = package.read("Fontan_Exercise_Sim/ref_params.csv").decode("latin1")
                rows = list(csv.reader(ref.splitlines()))
                values = [float(row[2]) for row in rows[1:]]
                if rows[0][2] != "current" or len(values) != 70 or values != result.setdefault("current", values):
                    raise ValueError("Unexpected reference vector")
                raw = package.read("Fontan_Exercise_Sim/rk4.f90").decode("latin1")
                text = raw.split("fe=(/", 1)[1].split("/)", 1)[0]
                terms = re.findall(r"\(\s*([+-]?\d+\.\d+)\s*,\s*([+-]?\d+\.\d+)\s*\)", text)
                # REAL(complex * exp(i theta)) uses minus the imaginary component.
                pairs = [[float(np.float32(a)), -float(np.float32(b))] for a, b in terms]
                if len(pairs) != 20 or pairs != result.setdefault("harmonics", pairs):
                    raise ValueError("Unexpected Fourier coefficients")
            for item in old["reports"]:
                key = body + str(item["MET"])
                base = f"MET{item['MET']}/"
                checked(z.read(base+"parameters.f90"), item["source_params_sha256"])
                initial = checked(z.read(base+"initVals.f90"), item["source_initial_sha256"])
                initial = [float(v) for v in initial.split()]
                # The archived literal parser includes default REAL rounding.
                lines = z.read(base+"params.txt").decode("ascii").splitlines()
                p = {k: float(v) for k, v in (line.split() for line in lines)}
                if len(p) != len(lines) or len(initial) != 33 or any(initial[21:]):
                    raise ValueError(f"{key} invalid input state or parameters")
                scales = [float(v) for v in z.read(base+"zparam").split()]
                result["cases"][key] = dict(parameters=p, initial=initial[:21], scales=scales)
    if list(result["cases"]) != CASES:
        raise ValueError("Incomplete input series")
    return result


def config(inputs, key, *, case=None, stage_only=False):
    if case is None:
        case = inputs["cases"][key]
    p, x = case["parameters"], case["initial"]
    if any(p[k] for k in ("P0iab", "Apiab", "Rmyo")) or p["Trr"] != 1:
        raise ValueError("Unsupported external pressures or myocardial resistance")
    chest = dict(Pext=p["P0ith"], Pext_amp=p["Apith"], Pext_period_s=60 / p["fr"])
    modules = []
    # Source indices are one-based. Vascular states are intraluminal pressures.
    for i, name, cap in [(1,"svc","Csvc"), (2,"ub","Cub"), (4,"ao","Cao"),
                         (6,"thao","Cthao"), (8,"abao","Cabao"), (10,"lega","Clega"),
                         (11,"legv","Clegv"), (12,"abivc","Cabivc"), (13,"thivc","Cthivc"),
                         (17,"l","Cl"), (18,"k","Ck"), (19,"i","Ci"),
                         (20,"p1","Ca1"), (21,"p2","Ca2")]:
        ext = chest if i in (1,4,6,13,20,21) else {}
        volume = p[cap] * (x[i-1] - ext.get("Pext", 0))
        modules.append(dict(type="C", name=name, C=p[cap], Vinit=volume, **ext))
    modules.append(dict(type="Junction", name="pul"))
    modules.append(dict(type="Chamber", name="sa", activation="additive_cosine",
                        Ea=1/p["CCsa"], A=p["csa"], B=p["dsa"], V0=p["Vsa0"], Vinit=x[13],
                        start=(p["T1"]-p["Tsas"]) % (60/p["fc"]), duration_s=p["Tsas"], **chest))
    ventricle = dict(type="Chamber", name="sv", activation="fourier", Ep=p["Eoffset"],
                     Ea=p["a"], V0=p["Vsv0"], Vinit=x[15], wave_period_s=p["Tsvs"]/.3,
                     cutoff_s=p["Tsvs"]*3.33333, harmonics=inputs["harmonics"], **chest)
    if key == "B6":
        ventricle["tangent"] = "signed"
    modules.append(ventricle)

    def edge(name, a, b, kind, **values):
        modules.append({"type": kind, "name": name, "from": a, "to": b, **values})

    for name, a, b, i in [("uba","ao","ub",3), ("thao","ao","thao",5),
                          ("abao","thao","abao",7), ("lega","abao","lega",9)]:
        edge(name, a, b, "RL", R=p["R"+name], L=p["L"+name], Qinit=x[i-1])
    for name, a, b, r in [("ubv","ub","svc","Rubv"), ("la","thao","l","Rla"),
                          ("ka","thao","k","Rka"), ("ia","abao","i","Ria"),
                          ("legc","lega","legv","Rlegc"), ("abivc","abivc","thivc","R0abivc"),
                          ("kv","k","thivc","Rkv"), ("lv","l","thivc","Rlv"),
                          ("iv","i","l","Riv"), ("svc","svc","pul","Rsvc"),
                          ("ivc","thivc","pul","R0thivc"), ("pa1","pul","p1","Rp1"),
                          ("pa2","pul","p2","Rp2"), ("pv1","p1","sa","Rd1"),
                          ("pv2","p2","sa","Rd2")]:
        edge(name, a, b, "R", R=p[r])
    edge("legv", "legv", "abivc", "Valve", R=p["Rlegv"])
    edge("av", "sa", "sv", "Valve", R=0, L=p["Lav"], K=p["Kav"], Qinit=x[14])
    if stage_only:
        modules[-1]["contact"] = "stage_only"
    edge("ao", "sv", "ao", "Orifice", CQ=1/sqrt(p["Kao"]))
    return dict(title=f"Kung 2014 / {key} / 2018 parameters", hr=p["fc"], integrator="rk4",
                duration_s=DT*STEPS, total_steps=STEPS, sample_every=50, first_sample=49,
                modules=modules)


def model_yaml(model):
    return "# "+NOTICE+"\n"+yaml.safe_dump(model, sort_keys=False, width=100)
