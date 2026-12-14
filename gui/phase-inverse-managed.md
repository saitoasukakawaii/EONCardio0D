# Managed local phase inverse workbench

The offline editor and report viewer remain independent of native execution.
This optional local service uses the already-built **explicitly trusted**
`eon-phase-inverse` executable, with a single active task and a dedicated
local workspace. It is not a remote service or a multi-user sandbox.

From the repository root (replace paths with actual local paths):

```sh
python -B gui/phase_inverse_server.py --exe /path/to/eon-phase-inverse --workspace /path/to/private-inverse-runs --port 8765 --timeout 120
```

Open the printed http://127.0.0.1 address. On Windows use the actual .exe path.
Do not bind or forward this service to a public interface. Use a private
workspace outside the source checkout; do not commit research input data or
results. Keep existing workspace permissions restricted.

1. Create/export a JSON job in the editor, then select it on the task page.
2. Explicitly confirm a new task. The browser persists the original ID and
   SHA-256 in session storage before POST; the server persists submitted bytes
   and task identity before starting the worker. Same ID and same bytes are
   idempotent. Conflicting bytes are refused. The service does not queue
   another active task.
3. Refresh or use original-ID reconnect after an ambiguous submission.
   Browser reload does not POST. Only an explicit 404 for the same workspace
   permits a manual retry with the exact same bytes and ID.
4. Request cancellation. Only the direct child currently owned by the service
   is killed and reaped; no saved PID is signalled. Cancellation can race a
   completed result, so use the terminal receipt. A native exit 2 is retained
   as an unconverged diagnostic, not a successful fit.
5. Download the original job, receipt and available result. The report viewer
   checks native job/result algebraic consistency separately.

The workspace has up to 32 task directories. It retains submitted bytes,
metadata, native logs, original native result and terminal receipt as
applicable. Files are served only through a fixed allowlist; result publication
requires matching receipt and hashes. There is no automatic pruning,
automatic resubmission, optimizer checkpoint continuation, or general
process-tree cancellation. A normal service shutdown requests cancellation
and waits for the owned child. After a crash, an exclusive .owner.lock can
remain. Do **not** remove it until you have independently established the old
service and its native child are no longer running. After manual lock recovery
the service will report incomplete task records as interrupted or invalid;
it never automatically runs them. An interrupted optimization needs an
explicit new job and does not resume internal iterations.

HTTP is restricted to loopback Host, same Origin for mutations, and a
same-origin session token. The executable and workspace are set by the local
operator, not by an HTTP request. Local users/processes with workspace access
are trusted; receipt hashes are consistency checks rather than signatures
or clinical validation.

Targeted verification (no large historical case replay):

```sh
python -B -m unittest discover -s gui -p test_phase_inverse_tasks.py -v
node --check gui/static/phase-inverse-run.js
python -B gui/test_phase_inverse_managed_browser.py --exe /path/to/eon-phase-inverse
```

Browser tests require Playwright Chromium. Dual-platform CI builds the
native-only CLI and exercises one new small managed-path solve, along with
deterministic loss/reconnect/cancel tests. The other supported backends are
discovered from the executable at runtime; full four-backend managed browser
qualification is a separate gate.
