# SPDX-License-Identifier: Apache-2.0
"""Read-only, redacted inspection of a private synthetic recovery ledger."""
from contextlib import closing
from dataclasses import dataclass
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

from worker_ledger import (
    Unavailable, LIMIT, INITIAL_COOLDOWN_NS, MAX_COOLDOWN_NS,
)

MAX_BYTES = 1024 * 1024
SCHEMA = {
    "state": "CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), boot TEXT NOT NULL, lease TEXT)",
    "starts": "CREATE TABLE starts (ns INTEGER NOT NULL)",
    "circuit": "CREATE TABLE circuit (id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER NOT NULL, until_ns INTEGER, backoff INTEGER NOT NULL)",
}


@dataclass(frozen=True)
class RecoverySummary:
    state: str
    recorded_starts: int
    consecutive_failures: int


def inspect_recovery(directory):
    """Inspect only; even a clear ledger is not a grant or proof of OS cleanup.

    The caller must control the private directory. No protection against
    concurrent replacement by the same trusted filesystem owner is implied.
    """
    try:
        root = Path(directory)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise Unavailable("private directory required")
        path = root / "worker.sqlite3"
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or not 0 < info.st_size <= MAX_BYTES):
            raise Unavailable("private ledger required")
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        uri = path.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1, isolation_level=None)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            deadline = time.monotonic() + 1
            db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
            if db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0] > MAX_BYTES:
                raise Unavailable("ledger too large")
            schema = db.execute("SELECT name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 4").fetchall()
            if len(schema) != 3 or dict(schema) != SCHEMA:
                raise Unavailable("unknown schema")
            states = db.execute("SELECT id,boot,lease FROM state LIMIT 2").fetchall()
            circuits = db.execute("SELECT id,failures,until_ns,backoff FROM circuit LIMIT 2").fetchall()
            starts = db.execute("SELECT ns FROM starts LIMIT ?", (LIMIT + 1,)).fetchall()
            if len(states) != 1 or len(circuits) != 1 or len(starts) > LIMIT:
                raise Unavailable("invalid state")
            sid, epoch, lease = states[0]
            cid, failures, until, backoff = circuits[0]
            if (sid != 1 or cid != 1 or not isinstance(epoch, str) or not epoch
                    or (lease is not None and (type(lease) is not str or not re.fullmatch(r"[0-9a-f]{64}", lease)))
                    or type(failures) is not int or not 0 <= failures <= 3
                    or (until is not None and (type(until) is not int or until < 0))
                    or type(backoff) is not int or not INITIAL_COOLDOWN_NS <= backoff <= MAX_COOLDOWN_NS
                    or any(type(ns) is not int or ns < 0 for (ns,) in starts)):
                raise Unavailable("invalid state")
            # Cross-field checks describe the current fixture's reachable
            # ledger states, not permission to run or settle a worker.
            if ((failures == 3) != (until is not None)
                    or (failures < 3 and backoff != INITIAL_COOLDOWN_NS)
                    or (lease is not None and not starts)):
                raise Unavailable("inconsistent recovery state")
            # Monotonic timestamps are comparable only on this boot.
            if epoch == boot and any(ns > time.monotonic_ns() for (ns,) in starts):
                raise Unavailable("inconsistent launch history")
            if epoch != boot:
                state = "quarantined" if epoch == "quarantine-restore" else "different-boot"
            elif lease is not None:
                state = "unresolved-lease"
            else:
                state = "no-recorded-lease"
            return RecoverySummary(state, len(starts), failures)
    except (OSError, sqlite3.Error, ValueError, Unavailable):
        raise Unavailable("recovery inspection unavailable") from None
