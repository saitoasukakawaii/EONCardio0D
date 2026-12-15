"""Opt-in loopback service for the native phase inverse CLI.

Run with an explicitly trusted executable and a private, local workspace.
Not a remote service, multi-user sandbox, or optimizer checkpoint engine.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit

from phase_inverse_tasks import Busy, TaskStore, JOB_LIMIT

from run_job import decode, bootstrap_options
import plot_bridge

STATIC = Path(__file__).resolve().parent / "static"

STATIC_FILES = {
    **{name + ".js": "text/javascript; charset=utf-8" for name in
       ("research_plot", "figure_formats", "figure_editor", "crc32", "run_logs", "workbench_onboarding", "solver_guides")},
    "workbench_onboarding.css": "text/css; charset=utf-8",
    "research_tools.css": "text/css; charset=utf-8",
    "phase-inverse-run.html": "text/html; charset=utf-8",
    "phase-inverse-run.js": "text/javascript; charset=utf-8",
    "phase-inverse-job.css": "text/css; charset=utf-8",
    "phase-inverse-job.html": "text/html; charset=utf-8",
    "phase-inverse-editor.js": "text/javascript; charset=utf-8",
    "phase_inverse_job.js": "text/javascript; charset=utf-8",
    "phase-inverse-result.html": "text/html; charset=utf-8",
    "phase-inverse-result-view.js": "text/javascript; charset=utf-8",
    "phase_inverse_result.js": "text/javascript; charset=utf-8",
}
TASK_PATH = re.compile(r"/api/jobs/([0-9a-f]{32})(?:/(cancel|resume|bootstrap|files/([a-z.]+)))?")


class LocalServer(ThreadingHTTPServer):
    def __init__(self, port, store):
        self.store = store
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = "127.0.0.1:" + str(self.server_port)
        self.origin = "http://" + self.host


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, status, data, kind="application/json; charset=utf-8", filename=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", 'attachment; filename="' + filename + '"')
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, data):
        self.reply(status, (json.dumps(data, ensure_ascii=True, allow_nan=False) + "\n").encode())

    def local(self, post=False):
        return (self.headers.get("Host") == self.server.host
                and self.headers.get("Origin", self.server.origin) == self.server.origin
                and (not post or self.headers.get("Origin") == self.server.origin)
                and self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none"))

    def authorized(self):
        value = self.headers.get("X-EON-Session", "")
        return value.isascii() and secrets.compare_digest(value, self.server.token)

    def target(self):
        parsed = urlsplit(self.path)
        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or "%" in parsed.path:
            raise ValueError("invalid request path")
        return parsed.path

    def body(self, cap):
        if self.headers.get("Transfer-Encoding") is not None:
            raise ValueError("transfer encoding is unsupported")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]):
            raise ValueError("invalid content length")
        size = int(lengths[0])
        if size > cap:
            raise ValueError("request exceeds size limit")
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise ValueError("incomplete body")
        return raw

    def do_GET(self):
        if not self.local():
            self.json(403, {"error": "loopback origin required"})
            return
        try:
            path = self.target()
            name = "phase-inverse-run.html" if path == "/" else path.removeprefix("/")
            if name in STATIC_FILES:
                self.reply(200, (STATIC / name).read_bytes(), STATIC_FILES[name])
                return
            if path == "/api/plot":
                self.json(200, {"available": plot_bridge.executable(STATIC.parents[1]) is not None, "session": True})
                return
            if path == "/api/session":
                self.json(200, {"token": self.server.token, "workspace_id": self.server.store.workspace_id, "max_jobs": 32, "single_active": True})
                return
            if not self.authorized():
                self.json(403, {"error": "local session token required"})
                return
            if path == "/api/jobs":
                self.json(200, {"jobs": self.server.store.list()})
                return
            match = TASK_PATH.fullmatch(path)
            if match:
                job_id, action, filename = match.groups()
                if action is None:
                    self.json(200, self.server.store.status(job_id))
                    return
                if filename:
                    self.reply(200, self.server.store.file(job_id, filename), filename=filename)
                    return
            self.json(404, {"error": "unknown route"})
        except FileNotFoundError:
            self.json(404, {"error": "unknown original task or file"})
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            self.json(400, {"error": str(exc)})

    def do_POST(self):
        if not self.local(post=True) or not self.authorized():
            self.json(403, {"error": "local origin and session token required"})
            return
        try:
            if self.target() == "/api/plot":
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("application/json required")
                data = json.loads(self.body(1048576))
                if not isinstance(data, dict):
                    raise ValueError("invalid plot")
                self.json(200, plot_bridge.render(STATIC.parents[1], data))
                return
            match = TASK_PATH.fullmatch(self.target())
            if not match:
                self.json(404, {"error": "unknown route"})
                return
            job_id, action, filename = match.groups()
            if action == "resume":
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("application/json required")
                obj = decode(self.body(512))
                if not isinstance(obj, dict) or set(obj) != {"parent", "workers"}:
                    raise ValueError("expected parent ID and workers")
                self.json(200, self.server.store.resume(job_id, obj["parent"], obj["workers"]))
                return
            if action in (None, "bootstrap"):
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("application/json required")
                raw = self.body(JOB_LIMIT)
                options = None
                if action == "bootstrap":
                    configs = self.headers.get_all("X-EON-Bootstrap") or []
                    if len(configs) != 1 or len(configs[0]) > 512:
                        raise ValueError("expected one bootstrap configuration")
                    options = bootstrap_options(decode(configs[0].encode("ascii")))
                self.json(200, self.server.store.submit(job_id, raw, options))
                return
            if action == "cancel":
                self.body(0)
                self.json(200, self.server.store.cancel(job_id))
                return
            self.json(404, {"error": "unknown route"})
        except Busy as exc:
            self.json(409, {"error": str(exc)})
        except FileNotFoundError:
            self.json(404, {"error": "unknown original task ID"})
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.json(400, {"error": str(exc)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    store = TaskStore(args.workspace, args.exe, args.timeout)
    try:
        with LocalServer(args.port, store) as server:
            print("Local phase inverse workbench: " + server.origin, flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        store.close()


if __name__ == "__main__":
    main()
