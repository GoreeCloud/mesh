#!/usr/bin/env python3
"""Fixed-code independent POSIX watchdog qualification; no production integration."""
import os
import selectors
import signal
import subprocess
import sys
import time
from pathlib import Path

WORKER = Path(__file__).with_name("worker_sandbox.py")
MODES = ("ok", "hang", "status")
DEGRADED = 10  # Meaningful only from a status worker.
DEADLINE = 0.75

def supervise(mode, locks=(), source=None):
    if mode not in MODES or os.name != "posix" or (mode == "status") != (source is not None):
        return 2
    child = subprocess.Popen(
        [sys.executable, "-I", "-B", str(WORKER), mode, str(os.getpid())],
        stdin=subprocess.DEVNULL if source is None else source, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True, close_fds=True, pass_fds=locks, env={"LANG":"C.UTF-8"},
    )
    outcome = "unavailable"
    deadline = time.monotonic() + DEADLINE
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(sys.stdin.fileno(), selectors.EVENT_READ)
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    break
                # Any data or EOF from the coordinator is a fail-closed cancellation.
                if sel.select(min(remaining,0.025)):
                    break
                code = child.poll()
                if code is not None:
                    if code == 0:
                        outcome = "ok"
                    elif code == DEGRADED and mode == "status":
                        outcome = "degraded"
                    break
    finally:
        if child.poll() is None:
            try: os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        # Do not report cleanup before OS wait confirms the fixed child exited.
        child.wait(timeout=2)
    print("MESH_WATCHDOG_" + outcome.upper() + "_REAPED", flush=True)
    return {"ok": 0, "degraded": 3}.get(outcome, 1)

if __name__ == "__main__":
    if len(sys.argv) not in (2, 4, 5):
        sys.exit(2)
    try:
        # The worker inherits the coordinator's two locks, so the kernel keeps
        # them held if this watchdog dies first. Never unlock or close them here.
        # A last argument is the owner response pipe for a status worker.
        sys.exit(supervise(sys.argv[1], tuple(int(fd) for fd in sys.argv[2:4]),
                           int(sys.argv[4]) if len(sys.argv) == 5 else None))
    except Exception:
        # No traceback or owner payload.
        sys.exit(2)
