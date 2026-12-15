"""Single-owner local native inverse task store.

No queued automatic replay, no arbitrary executable supplied by the client.
A job ID is a client-generated 32-hex idempotency key, not a process ID.
"""
import json
from pathlib import Path
import re
import secrets
import threading
import time
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experimental/phase-inverse-cli"))
from run_job import (BACKENDS, JOB_LIMIT, REPORT_LIMIT, bounded_read, decode, digest,
                     file_digest, require, run_job, write_atomic, bootstrap_options)

ID = re.compile(r"[0-9a-f]{32}")
MAX_JOBS = 32
BLOCK_WIDTH = 16  # bootstrap_blocks.hpp
META_LIMIT = 65536
RESULT_STATES = {"converged", "unconverged"}
TERMINAL = RESULT_STATES | {"failed", "cancelled", "interrupted", "invalid_receipt"}


class Busy(ValueError):
    pass


class TaskStore:
    def __init__(self, root, exe, timeout=120):
        self.root = Path(root).resolve()
        self.exe = Path(exe).resolve(strict=True)
        require(self.exe.is_file(), "native executable must be a file")
        require(type(timeout) is int and 1 <= timeout <= 3600, "invalid timeout")
        self.timeout = timeout
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.owner = self.root / ".owner.lock"
        # Exclusive across processes. Never automatically steal a stale lock:
        # a native child could survive an abrupt termination.
        try:
            with self.owner.open("xb") as stream:
                stream.write((json.dumps({"pid": os.getpid(), "started": time.time()})+"\n").encode())
        except FileExistsError as exc:
            raise Busy("workspace already owned; inspect .owner.lock before manual recovery") from exc
        try:
            identity = self.root / ".workspace-id"
            if not identity.exists():
                write_atomic(identity, (secrets.token_hex(16)+"\n").encode())
            require(identity.is_file() and not identity.is_symlink(), "invalid workspace identity")
            self.workspace_id = bounded_read(identity, 64).decode("ascii").strip()
            require(ID.fullmatch(self.workspace_id), "invalid workspace identity")
        except BaseException:
            self.owner.unlink()
            raise
        self.guard = threading.RLock()
        self.active = None
        self.thread = None
        self.closed = False

    def _path(self, job_id):
        require(isinstance(job_id, str) and ID.fullmatch(job_id), "invalid task ID")
        path = self.root / job_id
        require(not path.is_symlink(), "invalid task directory")
        return path

    def _ids(self):
        return sorted(p.name for p in self.root.iterdir()
                      if ID.fullmatch(p.name) and p.is_dir() and not p.is_symlink())

    def _read(self, path, cap):
        require(path.is_file() and not path.is_symlink(), "missing or invalid task file")
        return bounded_read(path, cap)

    def _metadata(self, path):
        obj = decode(self._read(path / "task.json", META_LIMIT))
        require(isinstance(obj, dict) and obj.get("job_id") == path.name
                and obj.get("schema_version") == 1, "invalid task metadata")
        if "bootstrap" in obj:
            bootstrap_options(obj["bootstrap"])
            require(re.fullmatch(r"[0-9a-f]{64}", obj["exe_sha256"]), "invalid executable digest")
            require("parent" not in obj or ID.fullmatch(obj["parent"]), "invalid parent ID")
        return obj

    def _blocks(self, path, total):
        # Consider only committed filenames. Native Cache.load validates each
        # checksum, run identity and coordinate before accepting its samples.
        cache = path / "blocks"
        if cache.is_symlink() or not cache.is_dir():
            return
        for start in range(0, total, BLOCK_WIDTH):
            block = cache / f"bootstrap-{start}.block"
            if block.is_symlink():
                raise ValueError("invalid checkpoint link")
            try:
                size = block.stat().st_size
            except FileNotFoundError:
                continue
            require(block.is_file() and 0 < size <= 32768, "invalid checkpoint file")
            yield block, min(BLOCK_WIDTH, total-start)

    def _progress(self, path, total):
        log = path / "run" / "native.stderr.log"
        completed = restored = 0
        try:
            raw = self._read(log, REPORT_LIMIT)
        except (OSError, ValueError):
            raw = b""
        for line in raw.splitlines():
            match = re.fullmatch(rb"bootstrap ([0-9]{1,4})/([0-9]{1,4}) (computed|restored)", line)
            if not match or int(match[2]) != total or int(match[1]) != min(total, completed+BLOCK_WIDTH):
                continue
            current = int(match[1])
            if match[3] == b"restored":
                restored += current-completed
            completed = current
        return {"completed": completed, "restored": restored, "total": total}

    def _snapshot(self, job_id):
        snap = self._task_state(job_id)
        if "bootstrap" in snap and snap["state"] in {"cancelled", "failed", "interrupted"}:
            try:
                blocks = self._blocks(self._path(job_id), snap["bootstrap"]["count"])
                snap["checkpoint_samples"] = sum(size for _, size in blocks)
                snap["checkpointed"] = snap["checkpoint_samples"] > 0
            except (OSError, ValueError):
                # A damaged cache does not invalidate a cancellation receipt.
                snap["checkpoint_error"] = True
        return snap

    def _task_state(self, job_id):
        path = self._path(job_id)
        if not path.exists():
            raise FileNotFoundError("unknown original task ID")
        try:
            meta = self._metadata(path)
            require(isinstance(meta.get("job_sha256"), str)
                    and re.fullmatch(r"[0-9a-f]{64}", meta["job_sha256"])
                    and meta.get("backend") in BACKENDS
                    and isinstance(meta.get("submitted_at"), (float, int)),
                    "invalid task metadata fields")
        except (OSError, ValueError, TypeError, KeyError):
            return {"job_id": job_id, "state": "invalid_receipt", "files": []}
        base = {**meta, "state": "interrupted", "files": []}
        run = path / "run"
        if run.is_symlink():
            return {**base, "state": "invalid_receipt"}
        if "bootstrap" in meta:
            base["progress"] = self._progress(path, meta["bootstrap"]["count"])
            base["checkpointed"] = False
        if (run / "receipt.json").exists():
            try:
                receipt = decode(self._read(run / "receipt.json", META_LIMIT))
                require(isinstance(receipt, dict) and receipt.get("schema_version") == 1
                        and receipt.get("job_sha256") == meta["job_sha256"]
                        and receipt.get("backend") == meta["backend"]
                        and receipt.get("bootstrap") == meta.get("bootstrap"),
                        "receipt does not match submitted job")
                state = receipt.get("status")
                require(state in RESULT_STATES | {"failed", "cancelled"}, "invalid receipt status")
                submitted = self._read(path / "submitted.json", JOB_LIMIT)
                require(digest(submitted) == meta["job_sha256"], "submitted bytes changed")
                files = ["submitted.json", "receipt.json"]
                if state in RESULT_STATES:
                    job = self._read(run / "job.json", JOB_LIMIT)
                    result = self._read(run / "result.json", REPORT_LIMIT)
                    require(digest(job) == meta["job_sha256"] and
                            digest(result) == receipt.get("result_sha256") and
                            receipt.get("exit_code") == (0 if state == "converged" else 2),
                            "invalid result receipt or bytes")
                    files += ["job.json", "result.json"]
                else:
                    require(receipt.get("result_sha256") is None, "failed receipt publishes result")
                return {**base, "state": state, "files": files,
                        "exit_code": receipt.get("exit_code"), "error": receipt.get("error")}
            except (OSError, ValueError, TypeError, KeyError):
                return {**base, "state": "invalid_receipt"}
        if self.active and self.active[0] == job_id:
            return {**base, "state": "cancelling" if self.active[1].is_set() else "running"}
        # A process loss is NOT an optimizer checkpoint. Never use a saved
        # PID, restart an interrupted task, or treat partial stdout as output.
        return base

    def status(self, job_id):
        with self.guard:
            return self._snapshot(job_id)

    def list(self):
        with self.guard:
            return [self._snapshot(i) for i in self._ids()]

    def resume(self, job_id, parent, workers):
        with self.guard:
            previous = self._snapshot(parent)
            require(previous["state"] in {"cancelled", "interrupted", "failed"}
                    and "bootstrap" in previous, "bootstrap is not resumable")
            source = self._path(parent)
            raw = self._read(source / "submitted.json", JOB_LIMIT)
            require(digest(raw) == previous["job_sha256"], "original job changed")
            options = bootstrap_options({**previous["bootstrap"], "workers": workers})
            return self.submit(job_id, raw, options, parent=parent)

    def submit(self, job_id, raw, bootstrap=None, *, parent=None):
        require(isinstance(raw, bytes) and 0 < len(raw) <= JOB_LIMIT, "invalid job size")
        job = decode(raw)
        require(isinstance(job, dict) and type(job.get("schema_version")) is int
                and job["schema_version"] == 1, "invalid job schema")
        backend = job.get("backend", "native_adjoint")
        require(isinstance(backend, str) and backend in BACKENDS, "unknown backend")
        if bootstrap is not None:
            bootstrap = bootstrap_options(bootstrap)
            require(backend != "eonopt_matrix_free_trust" and 1 <= len(job["variables"]) <= 16
                    and 1 <= sum(o["role"] == "training" for o in job["observations"]) <= 64,
                    "bootstrap requires an explicit backend, 1-16 variables and 1-64 training rows")
        sha = digest(raw)
        with self.guard:
            require(not self.closed, "service is closing")
            path = self._path(job_id)
            if path.exists():
                meta = self._metadata(path)
                require(meta["job_sha256"] == sha and meta.get("bootstrap") == bootstrap
                        and meta.get("parent") == parent
                        and self._read(path / "submitted.json", JOB_LIMIT) == raw,
                        "task ID already belongs to different bytes")
                return self._snapshot(job_id)
            if self.active:
                raise Busy("one native task is already active")
            require(len(self._ids()) < MAX_JOBS, "workspace task limit reached; use another workspace")
            extra = {}
            blocks = {}
            if bootstrap is not None:
                extra = {"bootstrap": bootstrap, "exe_sha256": file_digest(self.exe)}
            if parent is not None:
                source = self._path(parent)
                require(self._metadata(source)["exe_sha256"] == extra["exe_sha256"],
                        "executable changed since original bootstrap")
                for block, _ in self._blocks(source, bootstrap["count"]):
                    blocks[block.name] = self._read(block, 32768)
                require(blocks, "no completed checkpoint to resume")
                extra["parent"] = parent
            path.mkdir(mode=0o700)
            if blocks:
                (path / "blocks").mkdir(mode=0o700)
                for name, data in blocks.items():
                    write_atomic(path / "blocks" / name, data)
            write_atomic(path / "submitted.json", raw)
            meta = {"schema_version": 1, "job_id": job_id, "job_sha256": sha,
                    "backend": backend, "submitted_at": time.time(), **extra}
            write_atomic(path / "task.json", (json.dumps(meta)+"\n").encode())
            event = threading.Event()
            self.active = (job_id, event)
            self.thread = threading.Thread(target=self._worker, args=(path, event, extra), daemon=False)
            self.thread.start()
            return self._snapshot(job_id)

    def _worker(self, path, event, extra):
        try:
            kwargs = {}
            if extra:
                kwargs = {"bootstrap": extra["bootstrap"], "expected_exe": extra["exe_sha256"]}
            run_job(self.exe, path / "submitted.json", path / "run", self.timeout, event, **kwargs)
        finally:
            with self.guard:
                self.active = None

    def cancel(self, job_id):
        with self.guard:
            state = self._snapshot(job_id)
            if state["state"] in ("running", "cancelling"):
                self.active[1].set()
            return self._snapshot(job_id)

    def file(self, job_id, name):
        with self.guard:
            snap = self._snapshot(job_id)
            require(name in snap["files"], "file not published for this task")
            path = self._path(job_id)
            if name == "submitted.json":
                raw = self._read(path / name, JOB_LIMIT)
                require(digest(raw) == snap["job_sha256"], "submitted bytes changed")
                return raw
            receipt = decode(self._read(path / "run" / "receipt.json", META_LIMIT))
            if name == "receipt.json":
                return self._read(path / "run" / name, META_LIMIT)
            raw = self._read(path / "run" / name, JOB_LIMIT if name == "job.json" else REPORT_LIMIT)
            expected = snap["job_sha256"] if name == "job.json" else receipt["result_sha256"]
            require(digest(raw) == expected, "published bytes changed")
            return raw

    def close(self):
        with self.guard:
            if self.closed:
                return
            self.closed = True
            if self.active:
                self.active[1].set()
            thread = self.thread
        if thread:
            thread.join()
        self.owner.unlink()
