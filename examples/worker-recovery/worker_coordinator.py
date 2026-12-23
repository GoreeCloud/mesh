"""Fixed-code recovery composition; not a production execution interface."""
import os
import resource
import select
import stat
import subprocess
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    # Isolated Python excludes the script directory. Trust only our sibling modules.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from worker_ledger import Ledger, Unavailable
from worker_presence import NO_LEASE, announce, hold, slot

WATCHDOG = Path(__file__).with_name("worker_watchdog.py")
MEMORY_BYTES = 128 * 1024 * 1024  # For this process, and separately for its watchdog.
SOURCE = 3  # The parent passes an owner response pipe here in status mode.
RESULTS = {(0, b"MESH_WATCHDOG_OK_REAPED\n"): "ok",
           (3, b"MESH_WATCHDOG_DEGRADED_REAPED\n"): "degraded",
           (1, b"MESH_WATCHDOG_UNAVAILABLE_REAPED\n"): "unavailable"}


def _disconnected(control, timeout=0):
    return control is not None and bool(select.select([control], [], [], timeout)[0])


def _wait(watchdog, control):
    if control is None:
        watchdog.wait(timeout=4)
        return
    deadline = time.monotonic() + 4
    while watchdog.poll() is None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(watchdog.args, 4)
        if _disconnected(control, min(0.025, remaining)):
            # Only the watchdog can attest that its child has been reaped.
            watchdog.stdin.close()
            watchdog.wait(timeout=3)
            return


def run(directory, mode, *, control=None, create=True, source=None):
    if mode not in ("ok", "hang", "status") or (mode == "status") != (source is not None):
        raise Unavailable("unsupported fixture")
    ledger = Ledger(directory, create=create)
    # Every process of this launch shares the lock, so an operator can later
    # tell an orphaned lease from one whose worker might still be running.
    # The slot does the same for the limit across all instances. Without a
    # free one, refuse before admission: no launch is charged.
    with hold(directory, create=True) as presence, slot(directory) as place:
        return _launch(ledger, mode, control, presence, place, source)


def _launch(ledger, mode, control, presence, place, source):
    if _disconnected(control):
        raise Unavailable("disconnected")
    try:
        lease = ledger.admit(lambda digest: announce(presence, digest, ledger.boot))
    except OSError:
        raise Unavailable("presence unavailable") from None
    # No caller-selected executable or environment. Owner bytes are never read
    # here: only the confined worker opens the response.
    fds = (presence, place) if source is None else (presence, place, source)
    try:
        with subprocess.Popen([sys.executable, "-I", str(WATCHDOG), mode, *map(str, fds)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, close_fds=True, pass_fds=fds,
                              env={"LANG":"C.UTF-8"}) as watchdog:
            try:
                _wait(watchdog, control)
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
    ledger.settle(lease, observed_close=True, succeeded=(outcome != "unavailable"))
    return "unavailable" if _disconnected(control) else outcome


def main():
    if len(sys.argv) != 3:
        return 1
    try:
        if sys.argv[1] == "--initialize":
            # Operator-only, offline provisioning. Never reuse a directory
            # whose history might be incomplete after state loss.
            directory = Path(sys.argv[2])
            if not directory.is_absolute():
                return 1
            directory.mkdir(mode=0o700)
            ledger = Ledger(directory)
            # Bind the unused ledger to this boot, so that it can be carried
            # across a reboot that happens before its first launch.
            with hold(directory, create=True) as presence:
                announce(presence, NO_LEASE, ledger.boot)
            return 0
        # The watchdog inherits both limits. Nothing here can raise them again.
        for limit, value in ((resource.RLIMIT_AS, MEMORY_BYTES), (resource.RLIMIT_CORE, 0)):
            resource.setrlimit(limit, (value, value))
        source = None
        if sys.argv[2] == "status":
            if not stat.S_ISFIFO(os.fstat(SOURCE).st_mode):
                return 1
            source = SOURCE
        outcome = run(sys.argv[1], sys.argv[2], control=sys.stdin.buffer, create=False, source=source)
        if outcome in ("ok", "degraded"):
            print("MESH_WORKER_READY" if outcome == "ok" else "MESH_WORKER_DEGRADED", flush=True)
            return 0
    except Exception:
        # Never expose paths, ledger details or child diagnostics.
        pass
    return 1


if __name__ == "__main__":
    sys.exit(main())
