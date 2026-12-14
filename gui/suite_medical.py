"""Optional local, operator-approved MedicalGeometryBundle v1 -> EONMesh handoff."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading

LIMIT = 4 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "metadata exceeds review budget")
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate metadata key")
        return result
    def invalid(value):
        raise ValueError("nonfinite metadata")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_ok(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def local_path(value, kind):
    require(isinstance(value, str) and Path(value).is_absolute(), "absolute operator path required")
    p = Path(value)
    require(not p.is_symlink(), "symlink not permitted in registered path")
    require(p.is_file() if kind == "file" else p.is_dir() if kind == "dir" else p.parent.is_dir() and
            (not p.exists() or p.is_dir()), "registered path unavailable")
    return p.resolve()


class MedicalMeshController:
    def __init__(self, slot, registry=None, invoke=None):
        self.slot = slot
        self.lock = threading.Lock()
        self.active = None
        self.thread = None
        self.closed = False
        self.jobs = {}
        self.results = {}
        self.error = None
        self.invoke = invoke or self._invoke
        if registry:
            try:
                data = read_json(registry)
                require(set(data) == {"schema","executable","executable_sha256","jobs"} and
                        data["schema"] == "eon-suite-medical-mesh-registry.v1", "invalid trusted mesh registry")
                self.exe = local_path(data["executable"], "file")
                self.pin = data["executable_sha256"]
                require(hash_ok(self.pin) and sha(self.exe) == self.pin, "mesh CLI digest mismatch")
                require(isinstance(data["jobs"], list) and 1 <= len(data["jobs"]) <= 8, "register 1-8 local cases")
                jobs = {}
                for j in data["jobs"]:
                    require(set(j) == {"id","label","source","output","manifest_sha256"}, "invalid registered case")
                    ident = j["id"]
                    require(isinstance(ident,str) and re.fullmatch("[A-Za-z0-9_-]{1,48}",ident) and ident not in jobs and
                            isinstance(j["label"],str) and 1 <= len(j["label"]) <= 80 and hash_ok(j["manifest_sha256"]),
                            "invalid registered case identity")
                    source = local_path(j["source"],"dir")
                    output = local_path(j["output"],"output")
                    require(source != output and source not in output.parents and output not in source.parents,
                            "output aliases source")
                    jobs[ident] = dict(j,source=source,output=output)
                outputs = [j["output"] for j in jobs.values()]
                require(len(set(outputs))==len(outputs) and all(a not in b.parents for a in outputs for b in outputs if a!=b),
                        "duplicate or nested registered output")
                require(all(s!=o and s not in o.parents and o not in s.parents for s in (j["source"] for j in jobs.values()) for o in outputs),
                        "registered output aliases another source")
                self.jobs = jobs
            except (ValueError, OSError, KeyError, TypeError, RecursionError) as exc:
                self.error = str(exc)[:300]

    def _invoke(self, args):
        require(not self.exe.is_symlink() and sha(self.exe)==self.pin,"trusted mesh CLI changed")
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            rc = subprocess.run([str(self.exe),*map(str,args)],cwd=self.exe.parent,stdin=subprocess.DEVNULL,
                                stdout=stdout,stderr=stderr,shell=False,check=False).returncode
            require(rc==0,"native EONMesh command failed; inspect local output, no automatic retry")
            stdout.seek(0)
            raw=stdout.read(LIMIT+1)
        require(len(raw)<=LIMIT,"mesh metadata exceeds review limit")
        return json.loads(raw)

    def _checked_source(self,j):
        root=j["source"]
        manifest=root/"manifest.json"
        require(not root.is_symlink() and not manifest.is_symlink() and sha(manifest)==j["manifest_sha256"],
                "medical source manifest differs from approved bytes")
        source=self.invoke(["medical-check",root])
        require(isinstance(source,dict) and source.get("schema")=="eonmedimage.medical-geometry-bundle" and
                source.get("version")==1 and source.get("coordinate_system")=="LPS" and source.get("units")=="mm" and
                source.get("manifest_sha256")==j["manifest_sha256"] and hash_ok(source.get("source_sha256")) and
                sha(manifest)==j["manifest_sha256"],"native medical check identity mismatch")
        return source

    def _checked_mesh(self,j,source):
        root=j["output"]
        require(root.is_dir() and not root.is_symlink(),"mesh output not available")
        manifest=root/"manifest.json"
        require(not manifest.is_symlink(),"mesh manifest symlink")
        before=sha(manifest)
        doc=read_json(manifest)
        require(doc.get("source_sha256")==source["source_sha256"],"mesh source geometry identity mismatch")
        # Also bind the original medical recipe. Native mesh build records the
        # exact resolved recipe; compare the source recipe after native checking.
        report=self.invoke(["check",root])
        require(isinstance(report,dict) and sha(manifest)==before,"mesh changed during native verification")
        return {"manifest_sha256":before,"quality":report,"source_sha256":doc["source_sha256"]}

    def _receipt_path(self,j):
        return j["output"].with_name(j["output"].name+".eon-medical-handoff.json")

    def _operate(self,j,action):
        source=self._checked_source(j)
        receipt=self._receipt_path(j)
        if action=="check-source":
            return {"source":source,"output_exists":j["output"].exists()}
        if action=="build":
            require(not j["output"].exists() and not j["output"].is_symlink() and
                    not receipt.exists() and not receipt.is_symlink(),"output or receipt exists; use original recheck")
            built=self.invoke(["medical-build",j["source"],"-o",j["output"]])
            require(isinstance(built,dict) and built.get("medical")==source,"native medical build receipt mismatch")
            checked=self._checked_mesh(j,source)
            require(self._checked_source(j)==source,"medical source changed during handoff")
            require(built.get("mesh")==checked["quality"],"native build and readback quality differ")
            body={"format":"eon-suite-medical-mesh-handoff","schema_version":1,
                  "source_manifest_sha256":source["manifest_sha256"],"source_sha256":source["source_sha256"],
                  "mesh_manifest_sha256":checked["manifest_sha256"],"native_executable_sha256":self.pin,
                  "scope":"native medical build and readback; local unsigned research evidence, not FSI or clinical validation"}
            with receipt.open("x",encoding="utf-8") as f:
                json.dump(body,f,indent=2)
                f.write("\n")
            return {"source":source,"mesh":checked,"receipt":body}
        require(action=="recheck","invalid action")
        require(receipt.is_file() and not receipt.is_symlink(),"no original handoff receipt; do not rebuild automatically")
        body=read_json(receipt)
        checked=self._checked_mesh(j,source)
        require(body.get("format")=="eon-suite-medical-mesh-handoff" and body.get("schema_version")==1 and
                body.get("source_manifest_sha256")==source["manifest_sha256"] and body.get("source_sha256")==source["source_sha256"] and
                body.get("mesh_manifest_sha256")==checked["manifest_sha256"] and body.get("native_executable_sha256")==self.pin and
                self._checked_source(j)==source,"original handoff evidence changed")
        return {"source":source,"mesh":checked,"receipt":body}

    def snapshot(self):
        with self.lock:
            return {"available":bool(self.jobs) and not self.closed,"configuration_error":self.error,
                    "active":dict(self.active) if self.active else None,
                    "jobs":[{"id":j["id"],"label":j["label"],"manifest_sha256":j["manifest_sha256"],
                             "last":self.results.get(j["id"])} for j in self.jobs.values()]}

    def start(self,body):
        require(isinstance(body,dict) and set(body)=={"job_id","action","manifest_sha256"},"only registered case and fixed action allowed")
        ident,action=body["job_id"],body["action"]
        require(isinstance(ident,str) and ident in self.jobs and action in ("check-source","build","recheck"),"unknown registered action")
        j=self.jobs[ident]
        require(body["manifest_sha256"]==j["manifest_sha256"],"approved source manifest changed")
        with self.lock:
            require(not self.closed and self.active is None,"mesh operation already active")
            require(self.slot.acquire(blocking=False),"shared native slot busy")
            self.active={"job_id":ident,"action":action}
            self.results.pop(ident,None)
            def work():
                try:
                    result={"ok":True,"action":action,**self._operate(j,action)}
                except Exception as exc:
                    result={"ok":False,"action":action,"error":str(exc)[:500]}
                finally:
                    with self.lock:
                        self.results[ident]=result
                        self.active=None
                        self.slot.release()
            self.thread=threading.Thread(target=work,name="eon-suite-medical-mesh",daemon=False)
            try:
                self.thread.start()
            except Exception:
                self.active=None
                self.slot.release()
                raise
        return {"accepted":True,"job_id":ident,"action":action}

    def close(self):
        with self.lock:
            self.closed=True
            worker=self.thread
        if worker is not None:
            worker.join()
