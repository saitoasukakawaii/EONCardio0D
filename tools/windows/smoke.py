"""Smoke-test an actual CLI or an unpacked Windows app in a non-ASCII directory."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def test_cli(exe, work, *, pv_work=False):
    src = work / "四腔心 case.yaml"
    out = work / "计算结果 output"
    shutil.copyfile(ROOT / "examples/mixed.yaml", src)
    cmd = [str(exe), str(src), "--out", str(out)]
    if pv_work:
        cmd.append("--pv-work")
    proc = subprocess.run(cmd, cwd=work,
                          stdout=subprocess.PIPE, check=True, timeout=90)
    summary = json.loads(proc.stdout)
    check(summary["converged"] and summary["CO_L_min"] > 0, "Mixed case failed")
    if pv_work:
        chambers = summary["pressure_volume"]["chambers"]
        check(sorted(row["node"] for row in chambers) == ["LA", "LV", "RA", "RV"],
              "Mixed case must report pressure-volume work for all four chambers")
    check(json.loads((out / (src.stem + ".json")).read_bytes()) == summary,
          "CLI stdout and JSON disagree")
    data = (out / (src.stem + ".csv")).read_bytes()
    check(len(data.splitlines()) == 801, "Unexpected mixed waveform length")
    print("CLI paths and outputs OK", flush=True)
    return summary, data


def test_bundle(folder, work, editor=False):
    check(os.name == "nt", "Run the portable application test on Windows")
    app = work / "便携版 EON"
    shutil.copytree(folder, app)
    # ModelServer.solve requests --pv-work for models containing chambers.
    expected, raw = test_cli(app / "eon-cardio0d.exe", work, pv_work=True)
    # No developer tools, PYTHONPATH or project directory on the DLL/module path.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env.update(PATH=os.path.join(os.environ["SystemRoot"], "System32"), TEMP=str(work), TMP=str(work))
    if editor:
        # Use the binaries in the actual extracted ZIP with portable relative paths.
        subprocess.run([str(app/"eon-smith2004.exe"), "smith.csv"], cwd=app, env=env,
                       check=True, timeout=90)
        with (app/"smith.csv").open() as f:
            smith=list(csv.DictReader(f))
        check(len(smith)==12000 and
              abs(sum(float(r["Q_AV"]) for r in smith[-3000:])*.00025-65.835314)<.005,
              "Smith beat 4 differs from the validated case")
        subprocess.run([str(app/"eon-tonini2025.exe"),"examples/tonini_driver/tonini.yaml",
                        "6000","2822.5978639519935","tonini.csv"], cwd=app, env=env,
                       check=True, timeout=90)
        with (app/"tonini.csv").open() as f:
            vol=[float(r["V_LV"]) for r in csv.DictReader(f) if int(r["beat"])==25]
        check(len(vol)==6000 and abs(max(vol)-min(vol)-64.10143)<.005, "Tonini SV mismatch")
        with (app/"examples/verified/mynard2012.csv").open("rb") as src:
            replay = subprocess.run([str(app/"eon-mynard2012.exe")], cwd=app, env=env,
                                    stdin=src, stdout=subprocess.PIPE, check=True, timeout=60)
        rows = list(csv.DictReader(replay.stdout.decode("ascii").splitlines()))
        for name, n, area in [("normal", 59, 6.8), ("mild", 162, 3.4)]:
            samples = [r for r in rows if r["case"] == name]
            check(len(samples)==n and sum(abs(float(r["eon_cm2"])-float(r["fig4_cm2"]))
                  for r in samples)/(area*n) <= .05, "Mynard Fig. 4 area mismatch")
            check(all(abs(float(r["eon_cm2"])-float(r["analytic_cm2"])) <= 1e-7
                      for r in samples), "Mynard state integration mismatch")
        with (app/"examples/verified/mynard_pulmonary_mitral.csv").open("rb") as src:
            replay = subprocess.run([str(app/"eon-valves2012.exe")], cwd=app, env=env,
                                    stdin=src, stdout=subprocess.PIPE, check=True, timeout=60)
        rows = list(csv.DictReader(replay.stdout.decode("ascii").splitlines()))
        check(len(rows) == 707, "Mynard Figs. 6-7 sample count")
        for name, n, area in [("PV", 168, 7.1), ("PV_PH", 159, 7.1),
                              ("MV", 189, 7.7), ("MV_MS", 191, 2.31)]:
            samples = [r for r in rows if r["case"] == name]
            check(len(samples) == n and sum(abs(float(r["eon128_cm2"])-float(r["observed_cm2"]))
                  for r in samples)/(area*n) <= .05, "Mynard Figs. 6-7 area mismatch " + name)
            check(all(abs(float(r["eon64_cm2"])-float(r["eon128_cm2"])) <= 1.e-4
                      for r in samples), "Mynard pressure subdivision mismatch " + name)
        with (work/"systemic.csv").open("wb") as output:
            subprocess.run([str(app/"eon-bjordalsbakke.exe"), "examples/verified/bjordalsbakke"],
                           cwd=app, env=env, stdout=output, check=True, timeout=90)
        subprocess.run([sys.executable, str(ROOT/"validation/replay/forward-expansion/results/check.py"),
                        str(work/"systemic.csv")], cwd=work, check=True, timeout=30)
        print("Packaged Smith, Mynard (Figs. 4, 6, 7), Tonini and Bjordalsbakke cases OK")
    proc = subprocess.Popen([str(app / "EONCardio0D-GUI.exe"), "--no-browser", "--port", "0"],
                            cwd=work, env=env, stdout=subprocess.PIPE)
    try:
        lines = queue.Queue()
        threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
        first = lines.get(timeout=30).decode("utf-8")
        match = re.search(r"http://127\.0\.0\.1:[0-9]+/", first)
        check(match, "GUI did not print its URL: " + first)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def request(path, payload=None):
            data = json.dumps(payload).encode() if payload is not None else None
            req = urllib.request.Request(match.group() + path, data, {"Content-Type": "application/json"})
            with opener.open(req, timeout=95) as response:
                return response.read()

        check(b"EONCardio0D" in request("") and b"Drawflow" in request("vendor/drawflow.min.js"),
              "Bundled web resources missing")
        models = json.loads(request("api/examples"))
        check(models["solver"] and {"ph4", "ph11", "ph20", "ph23", "mixed"} <= set(models["examples"]), "Examples or solver missing")
        model = json.loads(request("api/examples/mixed"))
        result = json.loads(request("api/run", model))
        check(result["summary"] == expected, "Bundle and CLI summaries differ")
        data = request(result["csv"].lstrip("/"))
        check(data == raw, "Bundle and CLI CSV bytes differ")
        check(len(list(csv.DictReader(io.StringIO(data.decode())))) == 800, "Incomplete beat")
        print("Relocated Windows GUI, solver, examples and full CSV OK", flush=True)
        if editor:
            subprocess.run([sys.executable, "-B", str(ROOT / "gui/test_editor.py"), "-v"],
                           env={**os.environ, "EON_GUI_URL": match.group()},
                           timeout=300, check=True)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc.stdout.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    kind = parser.add_mutually_exclusive_group(required=True)
    kind.add_argument("--cli", type=Path)
    kind.add_argument("--bundle", type=Path)
    parser.add_argument("--editor", action="store_true", help="Exercise the unpacked app in Chromium")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp) / "中文路径 model"
        directory.mkdir()
        if args.cli:
            test_cli(args.cli.resolve(), directory)
        else:
            test_bundle(args.bundle.resolve(), directory, args.editor)
