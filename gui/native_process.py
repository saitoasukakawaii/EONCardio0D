"""Bounded supervision for the synchronous, single-process native GUI CLIs.

Keep console streams on temporary files, never unbounded PIPE buffers. Limits
are checked while the child runs and once more after exit. These are monitored
application budgets, not an OS memory quota or a sandbox for arbitrary tools.
"""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time


MAX_CONSOLE = 1024 * 1024
MAX_ENTRIES = 4096
POLL_SECONDS = 0.05


def check_output_budget(root, maximum, max_entries=MAX_ENTRIES):
    """Bound both total bytes and traversal work without following links."""
    pending = [Path(root)]
    total = count = 0
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                count += 1
                if count > max_entries:
                    raise RuntimeError("Native output contains too many files or directories")
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    # Atomic output publication can rename a file during a scan.
                    continue
                if getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                    raise RuntimeError("Native output contains a link or nonregular file")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    total += info.st_size
                    if total > maximum:
                        raise RuntimeError("Native output exceeds the file byte budget")
                else:
                    raise RuntimeError("Native output contains a link or nonregular file")
    return total


def run_bounded(argv, *, cwd, timeout=90, output_limit=65 * 1024 * 1024,
                console_limit=MAX_CONSOLE, gui_log=False):
    """Return the exact CLI streams/exit code, or fail before publishing results.

    stdout and stderr each have a byte budget. This bridge launches the native
    CLI directly, with no shell and no supported descendant-process workflow.
    A failure always terminates and reaps that child before returning its slot.
    """
    if timeout <= 0:
        raise subprocess.TimeoutExpired(argv, timeout)
    deadline = time.monotonic() + timeout
    check_output_budget(cwd, output_limit)
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        child = subprocess.Popen(
            [str(a) for a in argv], cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=stderr,
            env={**os.environ, "EON_GUI_LOG": "1"} if gui_log else None,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            while True:
                for name, stream in (("stdout", stdout), ("stderr", stderr)):
                    if os.fstat(stream.fileno()).st_size > console_limit:
                        raise RuntimeError("Native " + name + " exceeds the console byte budget")
                check_output_budget(cwd, output_limit)
                if child.poll() is not None:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                try:
                    child.wait(timeout=min(POLL_SECONDS, remaining))
                except subprocess.TimeoutExpired:
                    pass
            # A fast child can finish between the last scan and poll().
            check_output_budget(cwd, output_limit)
            streams = []
            for name, stream in (("stdout", stdout), ("stderr", stderr)):
                stream.seek(0)
                raw = stream.read(console_limit + 1)
                if len(raw) > console_limit:
                    raise RuntimeError("Native " + name + " exceeds the console byte budget")
                streams.append(raw)
            return subprocess.CompletedProcess(argv, child.returncode, *streams)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()
