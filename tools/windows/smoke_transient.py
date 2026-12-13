"""Verify a relocated Windows bundle with a short RC and CVSim-21 prefix."""
import argparse
import csv
import io
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request

def check(condition,message):
    if not condition:raise RuntimeError(message)

def run(folder,work):
    check(os.name=="nt","Windows package test requires Windows")
    app=work/"便携瞬态 EON"
    shutil.copytree(folder,app)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env.update(PATH=os.path.join(os.environ["SystemRoot"],"System32"),TEMP=str(work),TMP=str(work))
    exe=app/"eon-transient.exe";rc=app/"examples/transient/rc.yaml"
    profile=app/"examples/cvsim21-transient.json"
    bound=app/"examples/transient/bound_feedback.yaml"
    for path in (exe,rc,profile,bound,app/"gui/transient_bridge.py",app/"gui/static/transient.html"):
        check(path.is_file(),"Missing packaged file: "+str(path))
    src=work/"阻容 模型.yaml";shutil.copyfile(rc,src);dest=work/"瞬态 输出"
    p=subprocess.run([str(exe),str(src),"--out",str(dest)],cwd=work,env=env,
                     capture_output=True,timeout=60,check=True)
    m=json.loads(p.stdout);check(m==json.loads((dest/"summary.json").read_bytes()),"CLI metadata disagreement")
    check(m["backend"]=="hybrid_bdf" and m["status"]=="completed_transient","CLI status")
    rows=list(csv.DictReader(io.StringIO((dest/"waveform.csv").read_text(encoding="utf-8"))))
    error=max(abs(float(x["V_A"])-(20-19*math.exp(-float(x["time_s"])/6))) for x in rows)
    check(len(rows)==129 and error<.001 and m["max_balance_error_ml"]<1e-7,"RC analytic or balance")
    bound_dest=work/"反馈 输出"
    bp=subprocess.run([str(exe),str(bound),"--out",str(bound_dest)],cwd=work,env=env,
                      capture_output=True,timeout=60,check=True)
    bm=json.loads(bp.stdout)
    br=list(csv.DictReader(io.StringIO((bound_dest/"waveform.csv").read_text(encoding="utf-8"))))
    berr=max(abs(float(x["feedback_r_applied"])-(2-math.exp(-max(0,float(x["time_s"])-.375)/.5))) for x in br)
    check(bm["backend"]=="bound_feedback_be" and len(br)==17 and berr<1e-12 and bm["event_count"]==2,"Packaged named feedback")
    proc=subprocess.Popen([str(app/"EONCardio0D-GUI.exe"),"--no-browser","--port","0"],
                          cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    try:
        lines=queue.Queue()
        threading.Thread(target=lambda:lines.put(proc.stdout.readline()),daemon=True).start()
        first=lines.get(timeout=30).decode("utf-8",errors="replace")
        match=re.search(r"http://127[.]0[.]0[.]1:[0-9]+/",first)
        check(match,"Isolated GUI launch failed: "+first)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def request(path,data=None):
            req=urllib.request.Request(match.group()+path,None if data is None else json.dumps(data).encode(),
                                       {"Content-Type":"application/json"})
            with opener.open(req,timeout=95) as response:return response.read()
        capabilities=json.loads(request("api/transient"))
        check(capabilities=={"available":True,"profile":True},"Packaged solver discovery")
        check(b"transient.js" in request("transient.html"),"Packaged page")
        case=json.loads(request("api/transient/profile"))["case"]
        check(case==json.loads(profile.read_bytes()),"Profile differs")
        case.update(duration_s=1,sample_hz=128)
        result=json.loads(request("api/transient/run",{"case":case}))
        s=result["summary"]
        check(s["backend"]=="cvsim21_events" and s["status"]=="completed_transient","CVSim status")
        check(len(s["nodes"])==21 and len(s["branches"])==24 and s["max_balance_error_ml"]<1e-7,"CVSim topology or balance")
        wave=list(csv.DictReader(io.StringIO(request(result["csv"].lstrip("/")).decode())))
        ev=list(csv.DictReader(io.StringIO(request(result["event_csv"].lstrip("/")).decode())))
        check(len(wave)==129 and float(wave[0]["time_s"])==0 and float(wave[-1]["time_s"])==1,"CVSim time grid")
        check(len(ev)==s["event_count"] and any(e["subject"]=="ventricles" for e in ev),"CVSim events")
        print("EON_PACKAGE_REPORT "+json.dumps({"rc_max_error_ml":error,"rc_samples":len(rows),
              "cv_samples":len(wave),"cv_events":len(ev),"cv_max_balance_ml":s["max_balance_error_ml"],
              "bound_samples":len(br),"bound_analytic_error":berr,
              "isolated_runtime":True,"unicode_paths":True}),flush=True)
    finally:
        proc.terminate();proc.wait(timeout=10);proc.stdout.close()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True);a=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:run(a.bundle.resolve(),Path(tmp))
