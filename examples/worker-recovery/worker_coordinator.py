"""Fixed-code recovery composition; not a production execution interface."""
import subprocess
import sys
from pathlib import Path
from worker_ledger import Ledger, Unavailable

WATCHDOG = Path(__file__).with_name("worker_watchdog.py")
RESULTS = {(0, b"MESH_WATCHDOG_OK_REAPED\n"): "ok",
           (1, b"MESH_WATCHDOG_UNAVAILABLE_REAPED\n"): "unavailable"}

def run(directory, mode):
    if mode not in ("ok", "hang"):
        raise Unavailable("unsupported fixture")
    ledger = Ledger(directory)
    lease = ledger.admit()
    # No caller-selected executable, environment, or child payload.
    try:
        with subprocess.Popen([sys.executable, "-I", str(WATCHDOG), mode],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, close_fds=True,
                              env={"LANG":"C.UTF-8"}) as watchdog:
            try:
                watchdog.wait(timeout=4)
            except subprocess.TimeoutExpired:
                # Disconnect the supervisor. If it cannot confirm cleanup,
                # retain the lease even if the supervisor itself exits.
                watchdog.stdin.close()
                try:
                    watchdog.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    watchdog.kill()
                    watchdog.wait(timeout=2)
                raise Unavailable("cleanup unresolved")
            outcome = RESULTS.get((watchdog.returncode, watchdog.stdout.read(128)))
            if outcome is None:
                raise Unavailable("cleanup unresolved")
    except (OSError, subprocess.SubprocessError):
        raise Unavailable("cleanup unresolved") from None
    ledger.settle(lease, observed_close=True, succeeded=(outcome == "ok"))
    return outcome
