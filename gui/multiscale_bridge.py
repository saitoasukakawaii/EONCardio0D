"""Bounded asynchronous bridge; only operator-configured native executables."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

FILES={"interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv","complete.json"}
MAX_OUTPUT=64*1024*1024
TIMEOUT=600

def configured(name):
    p=os.environ.get(name)
    return Path(p).expanduser().resolve() if p else None

class Jobs:
    def __init__(self,slot):
        self.slot=slot
        self.compiler=configured("EON_MULTISCALE_COMPILER")
        self.runner=configured("EON_MULTISCALE_EXE")
        self.python=configured("EON_MULTISCALE_PYTHON")
        if self.python is None and not getattr(sys,"frozen",False):
            self.python=Path(sys.executable).resolve()
        self.lock=threading.Lock()
        self.jobs={}
        self.closed=False

    @property
    def compiler_available(self):
        return bool(self.compiler and self.compiler.is_file() and self.python and self.python.is_file()
                    and os.access(self.python,os.X_OK))

    @property
    def available(self):
        return bool(self.compiler_available and self.runner and self.runner.is_file()
                    and os.access(self.runner,os.X_OK))

    @staticmethod
    def encode_graph(graph):
        if not isinstance(graph,dict) or graph.get("version")!=2:raise ValueError("Expected version 2 graph")
        content=json.dumps(graph,allow_nan=False)
        if len(content.encode())>1048576:raise ValueError("Graph exceeds 1 MiB")
        return content

    def compile_preview(self,graph):
        """Use the same authoritative compiler as the real run; no solver call."""
        if not self.compiler_available:raise ValueError("Configure EON_MULTISCALE_COMPILER first")
        content=self.encode_graph(graph)
        with self.lock:
            if self.closed:raise RuntimeError("Job manager closed")
            if not self.slot.acquire(blocking=False):raise ValueError("Another simulation is running")
        try:
            with tempfile.TemporaryDirectory(prefix="eon-compile-") as folder:
                root=Path(folder)
                (root/"graph.json").write_text(content,encoding="utf-8")
                job={"root":root,"cancel":threading.Event(),"progress":"compiling"}
                try:
                    self.process(job,[self.python,"-I",self.compiler,root/"graph.json","--out",root/"manifest.json"],time.monotonic()+10)
                except RuntimeError as e:
                    raise ValueError(str(e)[:2000]) from e
                f=root/"manifest.json"
                if not f.is_file() or f.stat().st_size>2*1024*1024:
                    raise ValueError("Invalid or oversized compiled manifest")
                manifest=json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(manifest,dict) or manifest.get("version")!=1 or not isinstance(manifest.get("domains"),list) or not isinstance(manifest.get("junctions"),list):
                    raise ValueError("Invalid compiled manifest shape")
                return manifest
        finally:self.slot.release()

    def submit(self,graph):
        if not self.available:raise RuntimeError("Configure EON_MULTISCALE_COMPILER and EON_MULTISCALE_EXE")
        content=self.encode_graph(graph)
        with self.lock:
            if self.closed:raise RuntimeError("Job manager closed")
            if not self.slot.acquire(blocking=False):raise ValueError("Another simulation is running")
            root=None
            ident=secrets.token_hex(16)
            try:
                while len(self.jobs)>=3:
                    old=next(iter(self.jobs.values()))
                    if old["status"] not in ("completed","failed","cancelled"):raise RuntimeError("Job capacity")
                    shutil.rmtree(old["root"],ignore_errors=True);del self.jobs[old["id"]]
                root=Path(tempfile.mkdtemp(prefix="eon-mixed-"))
                (root/"graph.json").write_text(content,encoding="utf-8")
                j={"id":ident,"status":"queued","progress":"queued","error":"",
                   "root":root,"cancel":threading.Event()}
                j["thread"]=threading.Thread(target=self.work,args=(j,),daemon=True)
                self.jobs[ident]=j;j["thread"].start()
            except BaseException:
                self.jobs.pop(ident,None)
                if root:shutil.rmtree(root,ignore_errors=True)
                self.slot.release();raise
            return self.snapshot(j)

    def snapshot(self,j):
        d={k:j[k] for k in ("id","status","progress","error")}
        if j["status"]=="completed":
            d["files"]={f:"/api/multiscale/jobs/"+j["id"]+"/"+f for f in sorted(FILES)}
        return d

    def get(self,ident):
        with self.lock:
            j=self.jobs.get(ident)
            return self.snapshot(j) if j else None

    def cancel(self,ident):
        with self.lock:
            j=self.jobs.get(ident)
            if not j:return None
            if j["status"] in ("queued","running"):
                j["cancel"].set();j["progress"]="cancelling"
            return self.snapshot(j)

    def file(self,ident,name):
        if name not in FILES:return None
        with self.lock:
            j=self.jobs.get(ident)
            if not j or j["status"]!="completed":return None
            f=j["root"]/"result"/name
            if not f.is_file() or f.stat().st_size>MAX_OUTPUT:return None
            return f.read_bytes()

    def change(self,j,**kw):
        with self.lock:j.update(kw)

    def process(self,j,argv,deadline):
        root=j["root"];log=root/"process.log"
        def tail():
            with log.open("rb") as f:
                f.seek(max(0,log.stat().st_size-2048))
                return f.read().decode("utf-8",errors="replace")
        def budget():
            if sum(x.stat().st_size for x in root.rglob("*") if x.is_file())>MAX_OUTPUT:
                raise RuntimeError("Output exceeds 64 MiB")
        if j["cancel"].is_set():raise InterruptedError("cancelled")
        with log.open("wb") as out:
            p=subprocess.Popen([str(a) for a in argv],cwd=root,stdin=subprocess.DEVNULL,
                               stdout=out,stderr=subprocess.STDOUT,
                               creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                while p.poll() is None:
                    if j["cancel"].is_set():raise InterruptedError("cancelled")
                    if time.monotonic()>deadline:raise RuntimeError("Simulation timed out")
                    budget()
                    last=re.findall(r"progress [0-9]+/[0-9]+",tail())
                    if last:self.change(j,progress=last[-1])
                    time.sleep(.1)
                if j["cancel"].is_set():raise InterruptedError("cancelled")
                if p.returncode:raise RuntimeError(tail() or "Native process exited "+str(p.returncode))
                budget()
            finally:
                if p.poll() is None:p.kill()
                p.wait()

    def work(self,j):
        root=j["root"];state="failed";error=""
        try:
            self.change(j,status="running",progress="compiling")
            deadline=time.monotonic()+TIMEOUT
            self.process(j,[self.python,"-I",self.compiler,root/"graph.json","--out",root/"manifest.json"],deadline)
            self.change(j,progress="native solver")
            self.process(j,[self.runner,root/"manifest.json",root/"result"],deadline)
            receipt=json.loads((root/"result"/"complete.json").read_text())
            if receipt.get("status")!="completed" or not all((root/"result"/f).is_file() for f in FILES):
                raise RuntimeError("Missing native completion receipt")
            state="completed"
        except InterruptedError:state="cancelled"
        except Exception as e:error=str(e)[:2000]
        finally:
            with self.lock:
                if j["cancel"].is_set():state="cancelled"
                self.slot.release()
                j.update(status=state,progress=state,error=error)

    def close(self):
        with self.lock:
            self.closed=True
            jobs=list(self.jobs.values())
            for j in jobs:j["cancel"].set()
        for j in jobs:
            j["thread"].join()
            shutil.rmtree(j["root"],ignore_errors=True)
