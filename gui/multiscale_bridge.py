"""Bounded asynchronous bridge; only operator-configured native executables."""
import json
import hashlib
import io
import zipfile
import math
import importlib.util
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

_study_spec=importlib.util.spec_from_file_location("_eon_parameter_study",Path(__file__).resolve().with_name("parameter_study.py"))
study_api=importlib.util.module_from_spec(_study_spec)
_study_spec.loader.exec_module(study_api)

FILES={"interfaces.csv","fields.csv","lumped.csv","ledger.csv","exchanges.csv","complete.json"}
PERIODIC_FILES={"periodic_last.csv","periodic_channels.csv","periodic_labels.csv","periodic_history.csv","periodic.json","complete.json"}
PERIODIC_OPTIONAL={"periodic_previous.csv"}
NATIVE_MANIFEST={"manifest.json","graph.json"}
MAX_OUTPUT=64*1024*1024
TIMEOUT=600
STUDY_TIMEOUT=1800
MAX_RETAINED_JOBS=6
MAX_CAMPAIGN_RECEIPTS=4096
STUDY_FILES={"study_report.json","calibrated_graph.json","calibrated_cases.json"}

def native_diagnostic(line):
    """Strict bounded protocol; never interpret free-form solver logs as counters."""
    if len(line)>256:return None
    try:
        a=line.decode("ascii").strip().split()
        if len(a)<2 or a[0]!="eon_diag":return None
        mode=a[1]
        if mode not in ("transient","periodic") or len(a)!=(13 if mode=="transient" else 7):return None
        def integer(s):
            if not re.fullmatch(r"[0-9]{1,15}",s):raise ValueError("counter")
            return int(s)
        def real(s):
            x=float(s)
            if not math.isfinite(x) or x<0:raise ValueError("real")
            return x
        k,total,accepted,rejected=map(integer,a[2:6]);t=real(a[6])
        if not 1<=k<=total or accepted<k or t<=0:return None
        out=dict(mode=mode,current=k,total=total,accepted_steps=accepted,rejected_steps=rejected,time_s=t)
        if mode=="transient":
            dt=real(a[7]);substeps,newton,linear,junction=map(integer,a[8:12]);residual=real(a[12])
            if not 0<dt<=t or junction>=512:return None
            out.update(last_dt_s=dt,native_1d_substeps=substeps,max_newton_iterations=newton,
                       linear_iterations=linear,worst_junction_index=junction,last_residual_m3=residual)
        return out
    except (ValueError,UnicodeError,OverflowError):return None

def diagnostic_topology(manifest):
    """Only native labels, port indices and connectivity; not a failed-run result file."""
    try:
        ds=manifest["domains"];js=manifest["junctions"]
        if not isinstance(ds,list) or not isinstance(js,list) or not 1<=len(ds)<=256 or not 1<=len(js)<=512:return None
        domains=[]
        for d in ds:
            cfg=d["config"];kind=d["dimension"]
            if kind=="0d":cfg={"modules":[{"name":m["name"]} for m in cfg["modules"]]}
            elif kind=="1d":cfg={"network":[{k:v[k] for k in ("label","sn","tn","inlet","outletType") if k in v} for v in cfg["network"]]}
            elif kind=="storage":cfg={"name":cfg["name"]}
            else:return None
            domains.append({"dimension":kind,"ports":d["ports"],"config":cfg})
        topology={"domains":domains,"junctions":[{"name":j["name"],"ports":j["ports"]} for j in js]}
        if len(json.dumps(topology,allow_nan=False))>256*1024:return None
        return topology
    except (KeyError,TypeError,ValueError):return None

def failure_location(message,topology):
    if not topology:return {}
    result={}
    models=re.findall(r"(?:failed at model|failed at model trial|Native trial failed at model) ([0-9]+)(?: port ([0-9]+))?",message)
    for i,p in models:
        i=int(i)
        if i>=len(topology["domains"]):continue
        result["domain"]=i
        if p and int(p)<len(topology["domains"][i]["ports"]):result["port"]=int(p)
        break
    m=re.search(r"worst residual junction (EON_J[0-9]+)",message)
    if m and any(j["name"]==m.group(1) for j in topology["junctions"]):
        result["worst_residual_junction"]=m.group(1)
    return result

def check_control_manifest(graph,manifest):
    raw=graph.get("settings",{})
    actual=manifest.get("settings",{})
    if "coupling" in raw and ("coupling" not in actual or raw["coupling"]!=actual["coupling"]):
        raise RuntimeError("Native compiler did not preserve requested coupling controls")
    if "coupling" not in raw and "coupling" in actual:
        raise RuntimeError("Native compiler introduced unrequested coupling controls")

def configured(name):
    p=os.environ.get(name)
    return Path(p).expanduser().resolve() if p else None

def portable_runtime(root):
    """Recognize the packaged runtime only as a complete local bundle."""
    root=Path(root)
    base=root/"multiscale"
    compiler=base/"multiscale_graph.py"
    runner=base/"eon-multiscale.exe"
    python=root/"runtime"/"python.exe"
    markers=[root/"runtime"/"python313._pth",base/"SHA256SUMS",base/"NOTICE.txt"]
    if not all(p.is_file() and not p.is_symlink() for p in [compiler,runner,python,*markers]):
        return None
    try:
        checksum=base/"SHA256SUMS"
        if checksum.stat().st_size>65536:return None
        entries={}
        for line in checksum.read_text(encoding="ascii").splitlines():
            m=re.fullmatch(r"([0-9a-fA-F]{64})[ \t]+([A-Za-z0-9][A-Za-z0-9_.+-]*)",line)
            if not m:return None
            digest,name=m.groups()
            if name.lower() in entries or not (name in ("eon-multiscale.exe","multiscale_graph.py") or name.lower().endswith((".dll",".txt",".md"))):
                return None
            path=base/name
            if not path.is_file() or path.is_symlink() or study_api.sha(path)!=digest.lower():return None
            entries[name.lower()]=digest.lower()
        if not {"eon-multiscale.exe","multiscale_graph.py","notice.txt"}<=set(entries):return None
        # Do not allow an undeclared DLL in the runner's search directory.
        if any(p.suffix.lower()==".dll" and p.name.lower() not in entries for p in base.iterdir()):return None
        return compiler.resolve(),runner.resolve(),python.resolve()
    except (OSError,UnicodeError,ValueError):
        return None

class Jobs:
    def __init__(self,slot):
        self.slot=slot
        self.calibration=configured("EON_OPT_CALIBRATION")
        self.design_cli=configured("EON_OPT_DESIGN_CLI")
        self.compiler=configured("EON_MULTISCALE_COMPILER")
        self.runner=configured("EON_MULTISCALE_EXE")
        self.python=configured("EON_MULTISCALE_PYTHON")
        if os.name=="nt" and not any((self.compiler,self.runner,self.python)):
            bundled=portable_runtime(Path(__file__).resolve().parents[1])
            if bundled:self.compiler,self.runner,self.python=bundled
        if self.python is None and not getattr(sys,"frozen",False):
            self.python=Path(sys.executable).resolve()
        self.lock=threading.Lock()
        self.jobs={}
        self.service_id=secrets.token_hex(16)
        # Never reuse a campaign job ID during this server instance, even after
        # the raw result is evicted. Keep only bounded, small receipt metadata.
        self.campaign_receipts={}
        self.campaign_sealed=set()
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
                check_control_manifest(graph,manifest)
                return manifest
        finally:self.slot.release()

    @property
    def inverse_available(self):
        return bool(self.available and self.calibration and self.calibration.is_file())

    @property
    def global_available(self):
        return bool(self.available and self.design_cli and self.design_cli.is_file() and os.access(self.design_cli,os.X_OK))

    def runtime_identity(self):
        return {"compiler_sha256":study_api.sha(self.compiler),"runner_sha256":study_api.sha(self.runner),
                "python_sha256":study_api.sha(self.python)}

    def submit(self,graph=None,study=None,source_job=None,*,campaign=None):
        if not self.available:raise RuntimeError("Configure EON_MULTISCALE_COMPILER and EON_MULTISCALE_EXE")
        with self.lock:
            if self.closed:raise RuntimeError("Job manager closed")
            prepared=None
            campaign_identity=None
            if campaign is not None:
                if study is not None or source_job is not None:raise ValueError("Campaign request cannot be a study")
                if not isinstance(campaign,dict) or set(campaign)!={"service_id","job_id","graph_json","graph_sha256"}:raise ValueError("Invalid campaign request")
                service,client_id,graph_json=(campaign[k] for k in ("service_id","job_id","graph_json"))
                if service!=self.service_id:raise ValueError("Native service instance changed; do not resubmit an old receipt")
                if not isinstance(client_id,str) or not re.fullmatch(r"[a-f0-9]{32}",client_id):raise ValueError("Invalid campaign job ID")
                if not isinstance(graph_json,str) or len(graph_json.encode("utf-8"))>1048576:raise ValueError("Invalid campaign graph bytes")
                def unique_pairs(pairs):
                    result={}
                    for k,v in pairs:
                        if k in result:raise ValueError("Duplicate graph field")
                        result[k]=v
                    return result
                graph=json.loads(graph_json,object_pairs_hook=unique_pairs)
                self.encode_graph(graph)
                digest=hashlib.sha256(graph_json.encode("utf-8")).hexdigest()
                if campaign["graph_sha256"]!=digest:raise ValueError("Campaign graph digest mismatch")
                campaign_identity={"service_id":service,"job_id":client_id,"graph_sha256":digest}
                old=self.campaign_receipts.get(client_id)
                if old:
                    if old!=campaign_identity:raise ValueError("Campaign job ID belongs to a different graph")
                    if client_id in self.campaign_sealed:raise ValueError("Campaign submission sealed before acceptance; do not resubmit")
                    j=self.jobs.get(client_id)
                    if j:return self.snapshot(j)
                    raise ValueError("Campaign job already accepted; raw result expired; do not resubmit")
                if client_id in self.jobs:raise ValueError("Campaign job ID already in use")
                if len(self.campaign_receipts)>=MAX_CAMPAIGN_RECEIPTS:raise RuntimeError("Campaign receipt capacity reached; no new jobs accepted")
            if study is not None:
                if not isinstance(source_job,str):raise ValueError("Study requires a source job")
                source=self.jobs.get(source_job)
                if not source or source["status"]!="completed" or "study" in source:raise ValueError("Source native result missing or expired")
                if source.get("identity")!=self.runtime_identity():raise ValueError("Native runtime changed; rerun source graph")
                graph=json.loads((source["root"]/"graph.json").read_text(encoding="utf-8"))
                if "cases" in study or "data_id" in study:
                    def load_source(sid):
                        if not isinstance(sid,str):raise ValueError("Invalid case source")
                        s=self.jobs.get(sid)
                        if not s or s["status"]!="completed" or "study" in s:raise ValueError("Campaign source expired; rerun and capture case")
                        if s.get("identity")!=source["identity"]:raise ValueError("Campaign source runtime mismatch")
                        return (json.loads((s["root"]/"graph.json").read_text(encoding="utf-8")),s["root"]/"result",
                                s["periodic"],study_api.sha(s["root"]/"manifest.json"))
                    prepared=study_api.prepare_campaign(study,source_job,load_source)
                else:prepared=study_api.prepare(graph,study,source["root"]/"result",source["periodic"])
                if prepared["mode"]=="inverse" and not self.inverse_available:raise ValueError("Configure EON_OPT_CALIBRATION")
                if prepared["mode"] in study_api.GLOBAL_MODES and not self.global_available:raise ValueError("Configure EON_OPT_DESIGN_CLI")
            content=campaign["graph_json"] if campaign_identity else self.encode_graph(graph)
            if not self.slot.acquire(blocking=False):raise ValueError("Another simulation is running")
            root=None
            ident=campaign_identity["job_id"] if campaign_identity else secrets.token_hex(16)
            try:
                if not campaign_identity:
                    while ident in self.jobs or ident in self.campaign_receipts:ident=secrets.token_hex(16)
                protected={source_job}
                if prepared and "campaign" in prepared:protected.update(e["source_job"] for e in prepared["campaign"]["cases"])
                while len(self.jobs)>=MAX_RETAINED_JOBS:
                    old=next(v for v in self.jobs.values() if v["id"] not in protected)
                    if old["status"] not in ("completed","failed","cancelled"):raise RuntimeError("Job capacity")
                    shutil.rmtree(old["root"],ignore_errors=True);del self.jobs[old["id"]]
                root=Path(tempfile.mkdtemp(prefix="eon-mixed-"))
                (root/"graph.json").write_bytes(content.encode("utf-8"))
                j={"id":ident,"status":"queued","progress":"queued","error":"",
                   "periodic":isinstance(graph.get("settings"),dict) and "periodic" in graph["settings"],
                   "root":root,"cancel":threading.Event()}
                if prepared is not None:j.update(study=prepared,source_job=source_job,source_identity=source["identity"])
                j["thread"]=threading.Thread(target=self.work,args=(j,),daemon=True)
                if campaign_identity:
                    j["campaign_receipt"]=campaign_identity
                    self.campaign_receipts[ident]=campaign_identity
                self.jobs[ident]=j;j["thread"].start()
            except BaseException:
                self.jobs.pop(ident,None)
                if campaign_identity:self.campaign_receipts.pop(ident,None)
                if root:shutil.rmtree(root,ignore_errors=True)
                self.slot.release();raise
            return self.snapshot(j)

    def snapshot(self,j):
        d={k:j[k] for k in ("id","status","progress","error")}
        for k in ("diagnostic","stage","failure_location","campaign_receipt","warning"):
            if k in j:d[k]=j[k]
        if j["status"]=="failed" and "diagnostic_topology" in j:d["diagnostic_topology"]=j["diagnostic_topology"]
        if j["status"]=="completed":
            d["files"]={f:"/api/multiscale/jobs/"+j["id"]+"/"+f for f in sorted(j["files"])}
            if "summary" in j:d["summary"]=j["summary"]
        return d

    def get(self,ident):
        with self.lock:
            j=self.jobs.get(ident)
            return self.snapshot(j) if j else None

    def campaign_status(self,service_id,ident):
        with self.lock:
            if service_id!=self.service_id:return {"status":"service_changed","service_id":self.service_id}
            receipt=self.campaign_receipts.get(ident)
            if not receipt:return {"status":"not_found","service_id":self.service_id}
            if ident in self.campaign_sealed:return {"id":ident,"status":"sealed","campaign_receipt":dict(receipt)}
            j=self.jobs.get(ident)
            if j:return self.snapshot(j)
            return {"id":ident,"status":"expired","campaign_receipt":dict(receipt)}

    def seal_campaign(self,receipt):
        """Resolve a lost submission safely under the same lock as submit.

        Seal only an ID never accepted by this service. Any later POST with
        that ID is rejected. Existing accepted jobs are reported, not stopped.
        """
        with self.lock:
            if self.closed:raise RuntimeError("Job manager closed")
            if not isinstance(receipt,dict) or set(receipt)!={"service_id","job_id","graph_sha256"}:raise ValueError("Invalid campaign seal receipt")
            if receipt["service_id"]!=self.service_id:raise ValueError("Native service instance changed")
            ident=receipt["job_id"];digest=receipt["graph_sha256"]
            if not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident) or not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):
                raise ValueError("Invalid campaign seal identity")
            old=self.campaign_receipts.get(ident)
            if old is not None:
                if old!=receipt:raise ValueError("Campaign seal identity mismatch")
                if ident in self.campaign_sealed:return {"id":ident,"status":"sealed","campaign_receipt":dict(old)}
                j=self.jobs.get(ident)
                if j:return self.snapshot(j)
                return {"id":ident,"status":"expired","campaign_receipt":dict(old)}
            if ident in self.jobs:raise ValueError("Campaign job ID already in use")
            if len(self.campaign_receipts)>=MAX_CAMPAIGN_RECEIPTS:raise RuntimeError("Campaign receipt capacity reached; cannot seal new identity")
            self.campaign_receipts[ident]=dict(receipt)
            self.campaign_sealed.add(ident)
            return {"id":ident,"status":"sealed","campaign_receipt":dict(receipt)}

    def cancel_campaign(self,receipt):
        with self.lock:
            if not isinstance(receipt,dict) or set(receipt)!={"service_id","job_id","graph_sha256"}:raise ValueError("Invalid campaign cancel receipt")
            if receipt.get("service_id")!=self.service_id:raise ValueError("Native service instance changed")
            ident=receipt["job_id"]
            if not isinstance(ident,str) or self.campaign_receipts.get(ident)!=receipt:raise ValueError("Campaign cancellation identity mismatch")
            j=self.jobs.get(ident)
            if not j:return None
            if j["status"] in ("queued","running"):
                j["cancel"].set();j["progress"]="cancelling"
            return self.snapshot(j)

    def cancel(self,ident):
        with self.lock:
            j=self.jobs.get(ident)
            if not j:return None
            if j["status"] in ("queued","running"):
                j["cancel"].set();j["progress"]="cancelling"
            return self.snapshot(j)

    def file(self,ident,name):
        if name not in FILES|PERIODIC_FILES|PERIODIC_OPTIONAL|STUDY_FILES|NATIVE_MANIFEST:return None
        with self.lock:
            j=self.jobs.get(ident)
            if not j or j["status"]!="completed" or name not in j["files"]:return None
            f=j["root"]/name if name in NATIVE_MANIFEST else j["root"]/"result"/name
            if not f.is_file() or f.is_symlink() or f.stat().st_size>MAX_OUTPUT:return None
            raw=f.read_bytes()
            entry=j.get("summary",{}).get("native_file_inventory",{}).get(name)
            if entry and (len(raw)!=entry["bytes"] or hashlib.sha256(raw).hexdigest()!=entry["sha256"]):return None
            return raw

    def evidence_zip(self,ident):
        """Return a bounded, all-or-nothing ZIP of original completed native files.

        No study output or pending job can masquerade as a native completion.
        ZIP_STORED preserves the bytes and bounds packaging CPU and output size.
        The minimal report intentionally omits browser-only diagnostics.
        """
        with self.lock:
            j=self.jobs.get(ident)
            if not j or j["status"]!="completed" or "study" in j:return None
            summary=j.get("summary",{})
            inventory=summary.get("native_file_inventory")
            mode=summary.get("mode")
            if mode not in ("transient","periodic"):return None
            expected=(PERIODIC_FILES|(PERIODIC_OPTIONAL if summary.get("cycles",0)>=2 else set())
                      if mode=="periodic" else FILES if mode=="transient" else set())|NATIVE_MANIFEST
            if not isinstance(inventory,dict) or set(inventory)!=expected or set(j["files"])!=expected:return None
            try:
                total=sum(v["bytes"] for v in inventory.values())
                if total>MAX_OUTPUT or any(type(v["bytes"]) is not int or v["bytes"]<0 for v in inventory.values()):return None
                provenance=summary["provenance"]
                for name,key in (("graph.json","source_graph_sha256"),("manifest.json","manifest_sha256"),("complete.json","completion_sha256")):
                    if inventory[name]["sha256"]!=provenance.get(key):return None
                if mode=="periodic" and inventory["periodic.json"]["sha256"]!=provenance.get("periodic_metadata_sha256"):return None
                output=io.BytesIO()
                metadata={}
                with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_STORED,allowZip64=False) as archive:
                    for name in sorted(expected):
                        path=j["root"]/name if name in NATIVE_MANIFEST else j["root"]/"result"/name
                        item=inventory[name]
                        if not path.is_file() or path.is_symlink() or path.stat().st_size!=item["bytes"]:return None
                        with path.open("rb") as raw_file:
                            raw=raw_file.read(item["bytes"]+1)
                        if len(raw)!=item["bytes"] or hashlib.sha256(raw).hexdigest()!=item["sha256"]:return None
                        archive.writestr(name,raw)
                        if name in ("manifest.json","complete.json","periodic.json"):
                            if len(raw)>16*1024*1024:return None
                            metadata[name]=json.loads(raw.decode("utf-8"))
                    manifest=metadata["manifest.json"]
                    receipt=metadata["complete.json"]
                    periodic=metadata.get("periodic.json")
                    if manifest.get("version")!=1 or not isinstance(manifest.get("domains"),list) or not isinstance(manifest.get("junctions"),list) or receipt.get("status")!="completed":return None
                    converged=summary.get("converged") if mode=="periodic" else None
                    if mode=="periodic":
                        if receipt.get("mode")!="periodic" or type(converged) is not bool or receipt.get("converged") is not converged or periodic.get("converged") is not converged:return None
                    elif receipt.get("mode")=="periodic":return None
                    report={"format":"eon-native-computation-report","schema_version":1,"job_id":ident,
                            "mode":mode,"converged":converged,
                            "scope":"raw native evidence only; browser diagnostics not included; no clinical or literature validation claim",
                            "provenance":provenance,"manifest":manifest,"native_completion":receipt,
                            "periodic_metadata":periodic,"independent_transient_audit":None,"synchronization":None,
                            "retained_native_files":sorted(expected),"native_file_inventory":inventory}
                    encoded=json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
                    if len(encoded)>16*1024*1024:return None
                    archive.writestr("native-computation-report.json",encoded)
                # At most 64 MiB of raw files, 16 MiB of metadata and ZIP headers.
                if output.tell()>MAX_OUTPUT+16*1024*1024+65536:return None
                return output.getvalue()
            except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError,zipfile.LargeZipFile):
                return None

    def change(self,j,**kw):
        with self.lock:j.update(kw)

    def process(self,j,argv,deadline,full_output=False,native_diagnostics=False):
        root=j["root"]
        def budget():
            if sum(x.stat().st_size for x in root.rglob("*") if x.is_file())>MAX_OUTPUT:
                raise RuntimeError("Output exceeds 64 MiB")
        if j["cancel"].is_set():raise InterruptedError("cancelled")
        p=subprocess.Popen([str(a) for a in argv],cwd=root,stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        # Native kernels can emit very large diagnostic streams. Drain
        # continuously, retain only a bounded error tail, and recognize
        # complete progress lines. The output budget covers actual files.
        capture={"tail":b"","error":None,"full":bytearray()}
        # Drain concurrently so even a full stderr pipe cannot stall stdout.
        # Only stdout participates in the progress / version protocol.
        def drain_errors():
            try:
                while True:
                    chunk=p.stderr.read1(8192)
                    if not chunk:break
                    capture["stderr"]=(capture["stderr"]+chunk)[-8192:]
            except Exception as exc:
                capture["error"]=str(exc)
        capture["stderr"]=b""
        def drain():
            pending=b""
            try:
                while True:
                    chunk=p.stdout.read1(8192)
                    if not chunk:break
                    capture["tail"]=(capture["tail"]+chunk)[-8192:]
                    if full_output:
                        if len(capture["full"])+len(chunk)>256*1024:raise RuntimeError("CLI output exceeds 256 KiB")
                        capture["full"].extend(chunk)
                    data=pending+chunk
                    lines=data.split(b"\n");pending=lines.pop()[-256:]
                    last=None;diag=None
                    for line in lines:
                        match=re.fullmatch(rb"progress [0-9]+/[0-9]+\r?",line)
                        if match:last=match.group().decode("ascii").strip()
                        if native_diagnostics:
                            parsed=native_diagnostic(line)
                            if parsed is not None:diag=parsed
                    if last or diag:
                        update={}
                        if last:update["progress"]=last
                        if diag:
                            idx=diag.get("worst_junction_index");topology=j.get("diagnostic_topology")
                            if idx is not None and topology and idx<len(topology["junctions"]):diag["worst_junction"]=topology["junctions"][idx]["name"]
                            update["diagnostic"]=diag
                        self.change(j,**update)
            except Exception as e:capture["error"]=str(e)
        readers=[threading.Thread(target=fn,daemon=True) for fn in (drain,drain_errors)]
        for reader in readers:reader.start()
        try:
            while p.poll() is None:
                if j["cancel"].is_set():raise InterruptedError("cancelled")
                if time.monotonic()>deadline:raise RuntimeError("Simulation timed out")
                if capture["error"]:raise RuntimeError("Native output reader failed")
                budget();time.sleep(.1)
            for reader in readers:reader.join(timeout=5)
            if any(reader.is_alive() for reader in readers) or capture["error"]:raise RuntimeError("Native output reader failed to finish")
            if j["cancel"].is_set():raise InterruptedError("cancelled")
            error=capture["stderr"].decode("utf-8",errors="replace").strip()[-2000:]
            if p.returncode:
                # Some legacy tools print errors on stdout. Exclude known
                # telemetry even when they provide no failure detail.
                tail=capture["tail"].decode("utf-8",errors="replace").splitlines()
                detail="\n".join(line for line in tail if not line.startswith(("progress ","eon_diag "))).strip()
                raise RuntimeError(error or detail[-2000:] or "Native process exited "+str(p.returncode))
            if error:self.change(j,warning=error)
            budget()
            if full_output:return bytes(capture["full"])
        finally:
            if p.poll() is None:p.kill()
            p.wait()
            for reader,stream in zip(readers,(p.stdout,p.stderr)):
                reader.join(timeout=5)
                if not reader.is_alive():stream.close()

    @staticmethod
    def completed_files(root,periodic):
        receipt=json.loads((root/"complete.json").read_text(encoding="utf-8"))
        if receipt.get("status")!="completed":raise RuntimeError("Missing native completion receipt")
        if periodic:
            meta=json.loads((root/"periodic.json").read_text(encoding="utf-8"))
            if receipt.get("mode")!="periodic" or type(meta.get("converged")) is not bool or receipt.get("converged") is not meta["converged"]:
                raise RuntimeError("Inconsistent periodic completion receipt")
            cycles,limit,stable,required=(meta.get(k) for k in ("cycles","max_cycles","stable_cycles","required_stable_cycles"))
            if not all(type(x) is int for x in (cycles,limit,stable,required)) or not (1<=cycles<=limit and 0<=stable<cycles and required>0):
                raise RuntimeError("Invalid periodic cycle accounting")
            if meta["converged"]!=(stable>=required) or (not meta["converged"] and cycles!=limit):
                raise RuntimeError("Inconsistent periodic convergence")
            if meta.get("previous_available") is not (cycles>=2):raise RuntimeError("Invalid previous-beat receipt")
            files=PERIODIC_FILES|(PERIODIC_OPTIONAL if cycles>=2 else set())
            summary={k:meta[k] for k in ("converged","cycles","stable_cycles","required_stable_cycles","worst_scaled_error")}
            summary["mode"]="periodic"
        else:
            if receipt.get("mode")=="periodic":raise RuntimeError("Unexpected periodic receipt")
            files=FILES;summary={"mode":"transient"}
        if not all((root/f).is_file() for f in files):raise RuntimeError("Missing native result file")
        return files,summary

    def negotiate_controls(self,j,graph,manifest,deadline):
        check_control_manifest(graph,manifest)
        if "coupling" in graph.get("settings",{}):
            try:answer=self.process(j,[self.runner,"--coupling-options-version"],min(deadline,time.monotonic()+5),full_output=True)
            except InterruptedError:raise
            except Exception as e:raise RuntimeError("Native runner does not support explicit coupling controls") from e
            if answer.strip()!=b"EON_MULTISCALE_CONTROLS_1":raise RuntimeError("Native runner does not support explicit coupling controls")

    def work(self,j):
        root=j["root"];state="failed";error=""
        try:
            self.change(j,status="running",progress="compiling",stage="compiler")
            if "study" in j:
                self.work_study(j);state="completed";return
            j["identity"]=self.runtime_identity()
            deadline=time.monotonic()+TIMEOUT
            graph_digest=study_api.sha(root/"graph.json")
            self.process(j,[self.python,"-I",self.compiler,root/"graph.json","--out",root/"manifest.json"],deadline)
            manifest_digest=study_api.sha(root/"manifest.json")
            graph=json.loads((root/"graph.json").read_text(encoding="utf-8"))
            manifest=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
            self.change(j,stage="negotiating")
            self.negotiate_controls(j,graph,manifest,deadline)
            topology=diagnostic_topology(manifest)
            if topology:self.change(j,diagnostic_topology=topology)
            self.change(j,progress="native solver",stage="native")
            self.process(j,[self.runner,root/"manifest.json",root/"result"],deadline,native_diagnostics=True)
            self.change(j,stage="receipt")
            if manifest_digest!=study_api.sha(root/"manifest.json"):raise RuntimeError("Native manifest changed during solve")
            files,summary=self.completed_files(root/"result",j["periodic"])
            if j["identity"]!=self.runtime_identity():raise RuntimeError("Native runtime changed during solve")
            if graph_digest!=study_api.sha(root/"graph.json"):raise RuntimeError("Native source graph changed during solve")
            provenance={"source_graph_sha256":graph_digest,
                        "manifest_sha256":manifest_digest,
                        "completion_sha256":study_api.sha(root/"result"/"complete.json"),
                        "runtime":j["identity"]}
            if j["periodic"]:provenance["periodic_metadata_sha256"]=study_api.sha(root/"result"/"periodic.json")
            # Inventory the actual committed bytes, not re-serialized browser objects.
            inventory={}
            total=0
            for name in sorted(files|NATIVE_MANIFEST):
                path=root/name if name in NATIVE_MANIFEST else root/"result"/name
                if not path.is_file() or path.is_symlink():raise RuntimeError("Invalid native evidence file")
                length=path.stat().st_size
                total+=length
                if total>MAX_OUTPUT:raise RuntimeError("Native evidence exceeds output budget")
                inventory[name]={"bytes":length,"sha256":study_api.sha(path)}
            if inventory["graph.json"]["sha256"]!=graph_digest or inventory["manifest.json"]["sha256"]!=manifest_digest or inventory["complete.json"]["sha256"]!=provenance["completion_sha256"]:
                raise RuntimeError("Native evidence changed during inventory")
            if j["periodic"] and inventory["periodic.json"]["sha256"]!=provenance["periodic_metadata_sha256"]:
                raise RuntimeError("Native periodic evidence changed during inventory")
            self.change(j,files=files|NATIVE_MANIFEST,summary={**summary,"manifest_sha256":manifest_digest,"provenance":provenance,"native_file_inventory":inventory})
            state="completed"
        except InterruptedError:state="cancelled"
        except Exception as e:
            error=str(e)[:2000]
            if j.get("stage")=="native" and "study" not in j:
                where=failure_location(error,j.get("diagnostic_topology"))
                if where:self.change(j,failure_location=where)
        finally:
            with self.lock:
                if j["cancel"].is_set():state="cancelled"
                self.slot.release()
                j.update(status=state,progress=state,error=error)

    def work_study(self,j):
        root=j["root"];graph=json.loads((root/"graph.json").read_text(encoding="utf-8"))
        identity=self.runtime_identity()
        if identity!=j["source_identity"]:raise RuntimeError("Native runtime changed since baseline")
        problem=j["study"];deadline=time.monotonic()+STUDY_TIMEOUT
        calibration_hash=study_api.sha(self.calibration) if problem["mode"]=="inverse" else None
        mod=study_api.calibration_module(self.calibration) if calibration_hash else None
        calibrate=getattr(mod,"calibrate" if problem["algorithm"]=="gauss_newton" else "calibrate_pattern",None) if mod else None
        diagnostics=getattr(mod,"inverse_diagnostics",None) if mod else None
        if mod and not callable(calibrate):raise ValueError("Selected EONOpt algorithm unavailable")
        design_hash=study_api.sha(self.design_cli) if problem["mode"] in study_api.GLOBAL_MODES else None
        def cancel():
            if j["cancel"].is_set():raise InterruptedError("cancelled")
            if time.monotonic()>deadline:raise RuntimeError("Parameter study timed out")
        calls=0;receipts=[];controls_checked=False
        def forward(candidate,series=None,periodic=None,case="current"):
            if series is None:series=problem["series"]
            if periodic is None:periodic=j["periodic"]
            nonlocal calls,controls_checked
            cancel();calls+=1
            self.change(j,progress="native evaluation "+str(calls))
            with tempfile.TemporaryDirectory(prefix="candidate-",dir=root) as folder:
                d=Path(folder);task={**j,"root":d}
                (d/"graph.json").write_text(self.encode_graph(candidate),encoding="utf-8")
                self.process(task,[self.python,"-I",self.compiler,d/"graph.json","--out",d/"manifest.json"],deadline)
                manifest=json.loads((d/"manifest.json").read_text(encoding="utf-8"))
                check_control_manifest(candidate,manifest)
                if not controls_checked and "coupling" in candidate.get("settings",{}):
                    self.negotiate_controls(task,candidate,manifest,deadline);controls_checked=True
                self.process(task,[self.runner,d/"manifest.json",d/"result"],deadline)
                _,summary=self.completed_files(d/"result",periodic)
                y=study_api.observations(d/"result",series,periodic)
                receipts.append({"case":case,"graph_sha256":study_api.sha(d/"graph.json"),"manifest_sha256":study_api.sha(d/"manifest.json"),
                                 "completion_sha256":study_api.sha(d/"result"/"complete.json"),"summary":summary})
                return y
        def design_cli(mode,space,args,values=None):
            cancel()
            if study_api.sha(self.design_cli)!=design_hash:raise RuntimeError("EONOpt CLI changed")
            with tempfile.TemporaryDirectory(prefix="design-",dir=root) as folder:
                d=Path(folder);task={**j,"root":d}
                space_file=d/"space.txt";space_file.write_text(space,encoding="ascii")
                argv=[self.design_cli,mode,space_file,*args]
                if values is not None:
                    f=d/"values.txt";f.write_text("\n".join(repr(v) for v in values)+"\n",encoding="ascii");argv.append(f)
                raw=self.process(task,argv,min(deadline,time.monotonic()+30),full_output=True)
                return json.loads(raw.decode("utf-8"))
        if design_hash:
            report,candidate=study_api.run_global(graph,problem,forward,design_cli,cancel)
        elif "campaign" in problem:
            report,candidate=study_api.run_campaign(graph,problem,forward,calibrate,cancel,diagnostics)
        else:
            report,candidate=study_api.run_study(graph,problem,forward,calibrate,cancel,diagnostics)
        cancel()
        if identity!=self.runtime_identity() or (calibration_hash and calibration_hash!=study_api.sha(self.calibration)) or (design_hash and design_hash!=study_api.sha(self.design_cli)):
            raise RuntimeError("Study runtime changed")
        report.update(source_job=j["source_job"],runtime=identity,eonopt_calibration_sha256=calibration_hash,eonopt_design_cli_sha256=design_hash,
                      source_graph_sha256=study_api.sha(root/"graph.json"),native_receipts=receipts,
                      retention="bounded study retains extracted observations and receipt hashes; candidate raw files removed")
        out=root/"result";out.mkdir()
        (out/"study_report.json").write_text(json.dumps(report,allow_nan=False,indent=2),encoding="utf-8")
        files={"study_report.json"}
        if candidate is not None:
            (out/"calibrated_graph.json").write_text(json.dumps(candidate,allow_nan=False,indent=2),encoding="utf-8");files.add("calibrated_graph.json")
        if "campaign" in problem:
            bundle={"schema":1,"shared_parameters":report["final_parameters"],"cases":[
                {"name":e["name"],"role":e["role"],"data_id":e["data_id"],
                 "graph":study_api.changed_graph(e["graph"],problem["parameters"],report["final_parameters"])}
                for e in problem["campaign"]["cases"]]}
            (out/"calibrated_cases.json").write_text(json.dumps(bundle,allow_nan=False,indent=2),encoding="utf-8")
            files.add("calibrated_cases.json")
        self.change(j,files=files,summary={"mode":"study","study_mode":problem["mode"],"evaluations":calls})

    def close(self):
        with self.lock:
            self.closed=True
            jobs=list(self.jobs.values())
            for j in jobs:j["cancel"].set()
        for j in jobs:
            j["thread"].join()
            shutil.rmtree(j["root"],ignore_errors=True)
