"""Opt-in bridge to an operator-approved EONOpt 156C/D local task registry.

Trusted local code/specs and immutable filesystem material are prerequisites.
The browser supplies only a registered ID, fixed action and approved digest.
No shell, uploaded executable spec, implicit retry, lock stealing or process kill.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading

LIMIT = 4 * 1024 * 1024
SCRIPTS = ("gui_inverse_plan.py", "inverse_task.py", "inverse_task_view.py")
ACTIONS = frozenset(("prepare", "status", "run", "retry", "recover-audit", "verify", "view"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def strict_json(raw):
    def unique(pairs):
        out = dict(pairs)
        require(len(out) == len(pairs), "duplicate JSON field")
        return out
    def invalid(value):
        raise ValueError("nonfinite JSON constant: " + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def read_json(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "local JSON exceeds 4 MiB review limit")
    return strict_json(raw)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_hash(s):
    return isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s) is not None


def exact(x, fields):
    return isinstance(x, dict) and set(x) == set(fields)


def absolute(value, kind):
    require(isinstance(value, str) and Path(value).is_absolute(), "registry requires absolute local paths")
    p = Path(value)
    require(not p.is_symlink(), "registry path cannot be a symlink")
    if kind == "file":
        require(p.is_file(), "registered local file is missing")
    elif kind == "dir":
        require(p.is_dir(), "registered local directory is missing")
    else:
        require(p.parent.is_dir() and (not p.exists() or p.is_dir()), "task root must have an existing parent")
    return p.resolve()


def load_registry(path):
    doc = read_json(path)
    require(exact(doc, ("schema", "python", "tools", "script_sha256", "tasks")) and
            doc["schema"] == "eon-suite-inverse-registry.v1", "unsupported trusted registry")
    python = absolute(doc["python"], "file")
    tools = absolute(doc["tools"], "dir")
    pins = doc["script_sha256"]
    require(exact(pins, SCRIPTS) and all(is_hash(v) for v in pins.values()), "script pins required")
    for name in SCRIPTS:
        p = tools / name
        require(p.is_file() and not p.is_symlink() and sha(p) == pins[name], "controller script pin mismatch: " + name)
    tasks = {}
    roots = set()
    require(isinstance(doc["tasks"], list) and 1 <= len(doc["tasks"]) <= 8, "registry requires 1-8 tasks")
    for t in doc["tasks"]:
        require(exact(t, ("id", "label", "config", "request", "problem", "root", "plan_sha256",
                          "max_total_model_callbacks")), "invalid registered task")
        ident = t["id"]
        require(isinstance(ident, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", ident) and ident not in tasks,
                "invalid or duplicate task ID")
        require(isinstance(t["label"], str) and 1 <= len(t["label"]) <= 80, "invalid task label")
        require(is_hash(t["plan_sha256"]) and type(t["max_total_model_callbacks"]) is int and
                0 < t["max_total_model_callbacks"] <= 100000000, "explicit approved digest and callback cap required")
        paths = {k: absolute(t[k], "file" if k != "root" else "root") for k in ("config", "request", "problem", "root")}
        root = paths["root"]
        require(len(set(paths.values())) == 4 and all(root != p and root not in p.parents
                for k, p in paths.items() if k != "root"), "task root aliases a source")
        require(all(root != p and root not in p.parents and p not in root.parents for p in roots),
                "duplicate or nested task roots")
        roots.add(root)
        tasks[ident] = dict(t, **paths)
    return python, tools, dict(pins), tasks


class InverseController:
    def __init__(self, slot, registry=None, invoke=None):
        self.slot = slot
        self.lock = threading.Lock()
        self.active = None
        self.thread = None
        self.closed = False
        self.results = {}
        self.tasks = {}
        self.error = None
        self.invoke = invoke or self._invoke
        if registry:
            try:
                self.python, self.tools, self.pins, self.tasks = load_registry(registry)
            except (ValueError, OSError, TypeError, KeyError, RecursionError) as exc:
                self.error = "trusted registry unavailable: " + str(exc)[:300]

    def snapshot(self):
        with self.lock:
            return {"available": bool(self.tasks) and not self.closed, "configuration_error": self.error,
                    "active": dict(self.active) if self.active else None,
                    "tasks": [{"id": t["id"], "label": t["label"], "plan_sha256": t["plan_sha256"],
                               "max_total_model_callbacks": t["max_total_model_callbacks"],
                               "last": self.results.get(t["id"])} for t in self.tasks.values()]}

    def _invoke(self, script, args):
        path = self.tools / script
        require(script in SCRIPTS and not path.is_symlink() and sha(path) == self.pins[script],
                "controller script changed; restart with reviewed registry")
        # Trusted local installation. -E/-s ignore PYTHON* startup overrides and
        # user site; unlike -I they retain the script directory for native imports.
        command = [str(self.python), "-E", "-s", str(path), *map(str, args)]
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            code = subprocess.run(command, cwd=self.tools, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                  shell=False, check=False).returncode
            require(code == 0, "native command failed (exit %s); inspect the original task with Status" % code)
            stdout.seek(0)
            raw = stdout.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "native command output exceeds review limit")
        if script == "inverse_task_view.py":
            return raw.decode("ascii").strip()
        return strict_json(raw)

    def _bound_task(self, t):
        require(t["root"].is_dir() and not t["root"].is_symlink(), "original task directory missing")
        task = read_json(t["root"] / "task.json")
        binding = task.get("plan_binding", {})
        policy = task.get("execution_policy", {})
        require(task.get("schema") == "eonopt.inverse-task.v1" and is_hash(task.get("task_sha256")) and
                binding.get("schema") == "eonopt.inverse-plan-binding.v1" and
                binding.get("plan_sha256") == t["plan_sha256"] and
                Path(task["problem_path"]).resolve() == t["problem"] and
                task["identity"]["problem_sha256"] == sha(t["problem"]) == binding["problem_sha256"] and
                policy.get("schema") == "eonopt.inverse-execution-policy.v1" and
                policy.get("max_total_model_callbacks") == t["max_total_model_callbacks"],
                "original task differs from registered approval")
        return task

    def _status(self, t):
        if not t["root"].exists() and not t["root"].is_symlink():
            return {"status": "not_prepared", "attempt": 0}
        task = self._bound_task(t)
        status = self.invoke("inverse_task.py", ["status", "--root", t["root"]])
        require(isinstance(status, dict) and status.get("task_sha256") == task["task_sha256"] and
                status.get("status") in ("prepared", "running", "locked", "interrupted", "execution_failed",
                                         "audit_failed", "audited", "evidence_changed"), "native task status identity mismatch")
        budget = status.get("execution_budget")
        require(isinstance(budget, dict) and budget.get("max_total_model_callbacks") == t["max_total_model_callbacks"] and
                type(status.get("attempt")) is int and status["attempt"] >= 0, "native reservation policy missing")
        bound = task["max_declared_model_callbacks"]
        require(type(bound) is int and bound > 0 and
                budget.get("reserved_model_callbacks") == status["attempt"] * bound and
                budget.get("remaining_model_callbacks") == t["max_total_model_callbacks"] - status["attempt"] * bound >= 0 and
                budget.get("can_reserve_attempt") is (budget["remaining_model_callbacks"] >= bound),
                "native reservation accounting mismatch")
        return {k: status[k] for k in ("status", "attempt", "task_sha256", "state_sha256", "execution_budget",
                                      "audit_recovery_available", "stationary", "termination_reason")
                if k in status}

    def _operate(self, t, action):
        status = self._status(t)
        if action == "status":
            return {"native": status}
        if action == "prepare":
            require(status["status"] == "not_prepared", "task already exists; use Status")
            self.invoke("gui_inverse_plan.py", ["prepare", "--config", t["config"], "--request", t["request"],
                       "--problem", t["problem"], "--root", t["root"], "--expected-plan-sha256", t["plan_sha256"],
                       "--max-total-model-callbacks", t["max_total_model_callbacks"]])
            status = self._status(t)
            require(status["status"] == "prepared" and status["attempt"] == 0, "native prepare state mismatch")
            return {"native": status}
        root_args = ["--root", t["root"]]
        if action in ("run", "retry"):
            eligible = ("prepared",) if action == "run" else ("execution_failed", "interrupted")
            require(status["status"] in eligible and status["execution_budget"]["can_reserve_attempt"] is True,
                    "original state or cumulative callback cap blocks execution")
            # Native controller rechecks lock and identity and reserves before dispatch.
            self.invoke("inverse_task.py", ["run", *root_args, *(["--retry"] if action == "retry" else [])])
            after = self._status(t)
            require(after["status"] == "audited" and after["attempt"] == status["attempt"] + 1,
                    "native execution did not return an audited attempt")
            return {"native": after}
        if action == "recover-audit":
            require(status["status"] == "audit_failed" and status.get("audit_recovery_available") is True,
                    "no recoverable frozen report; no model retry")
            self.invoke("inverse_task.py", ["recover-audit", *root_args])
            after = self._status(t)
            require(after["status"] == "audited" and after["attempt"] == status["attempt"],
                    "audit-only recovery changed attempt or did not complete")
            return {"native": after}
        require(status["status"] == "audited", "an unlocked audited task is required")
        if action == "verify":
            self.invoke("inverse_task.py", ["verify", *root_args])
            after = self._status(t)
            require(after == status, "task changed during independent verification")
            return {"native": after, "verification": "native_independent_audit_recomputed"}
        if action == "view":
            with tempfile.TemporaryDirectory(prefix="eon-suite-view-") as tmp:
                path = Path(tmp) / "view.json"
                digest = self.invoke("inverse_task_view.py", ["build", *root_args, "--view", path])
                view = read_json(path)
            require(view.get("schema") == "eonopt.inverse-task-view.v1" and
                    view.get("qualification") == "independent_receipt_and_finite_difference_audit" and
                    is_hash(digest) and view.get("view_sha256") == digest and
                    view.get("source", {}).get("task_sha256") == status["task_sha256"] and
                    view.get("source", {}).get("state_sha256") == status.get("state_sha256") and
                    view.get("source", {}).get("plan_sha256") == t["plan_sha256"],
                    "audited GUI view identity mismatch")
            require(self._status(t) == status, "task changed during view audit")
            return {"native": status, "view": view}
        raise ValueError("unsupported action")

    def start(self, body):
        require(exact(body, ("task_id", "action", "plan_sha256")), "only registered task ID, action and approval allowed")
        ident, action = body["task_id"], body["action"]
        require(isinstance(ident, str) and ident in self.tasks and isinstance(action, str) and action in ACTIONS,
                "unregistered task or action")
        task = self.tasks[ident]
        require(body["plan_sha256"] == task["plan_sha256"], "approved plan digest changed")
        with self.lock:
            require(not self.closed and self.active is None, "a local operation is already active")
            require(self.slot.acquire(blocking=False), "shared native solver slot is busy")
            self.active = {"task_id": ident, "action": action}
            self.results.pop(ident, None)
            def work():
                try:
                    result = {"action": action, "ok": True, **self._operate(task, action)}
                except Exception as exc:
                    result = {"action": action, "ok": False, "error": str(exc)[:500]}
                finally:
                    with self.lock:
                        self.results[ident] = result
                        self.active = None
                        self.slot.release()
            self.thread = threading.Thread(target=work, name="eon-suite-inverse", daemon=False)
            try:
                self.thread.start()
            except Exception:
                self.active = None
                self.slot.release()
                raise
        return {"accepted": True, "task_id": ident, "action": action}

    def close(self):
        with self.lock:
            self.closed = True
            worker = self.thread
        if worker is not None:
            worker.join()
